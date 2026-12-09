// Browser/Node port of csp/solver.py (shared API 1.0, docs/API.md).
// Pure ES module with no dependencies, so it can be inlined into demo/index.html.
//
// The search is a line-by-line port: counters must equal results/parity.json.
// An optional `onEvent` callback receives a trace of what the search did. Trace
// bookkeeping never calls the counted `check`, so tracing cannot change counts.

export const CONFIGS = {
  C0: { select: 'static', order: 'static', infer: 'none' },
  C1: { select: 'mrv', order: 'static', infer: 'none' },
  C2: { select: 'mrv+degree', order: 'static', infer: 'none' },
  C3: { select: 'mrv+degree', order: 'static', infer: 'fc' },
  C4: { select: 'mrv+degree', order: 'static', infer: 'mac' },
  C5: { select: 'mrv+degree', order: 'lcv', infer: 'mac' },
};

// Integers ascending, then strings in code-point order (csp.ordered).
export function ordered(values) {
  return [...values].sort((a, b) => {
    const sa = typeof a === 'string', sb = typeof b === 'string';
    if (sa !== sb) return sa ? 1 : -1;
    if (sa) return a < b ? -1 : a > b ? 1 : 0;
    return a - b;
  });
}

const CONSTRAINTS = {
  different: () => (x, a, y, b) => a !== b,
  queens: (variables) => {
    const column = Object.fromEntries(variables.map((v, i) => [v, i]));
    return (x, a, y, b) => a !== b && Math.abs(a - b) !== Math.abs(column[x] - column[y]);
  },
};

// model: { variables, domains: {v: [values]}, neighbors: {v: [names]}, constraint: 'different'|'queens'|fn }
export function makeCSP(model) {
  const { variables } = model;
  const constraint = typeof model.constraint === 'function'
    ? model.constraint
    : CONSTRAINTS[model.constraint ?? 'different'](variables);
  const neighborSet = Object.fromEntries(variables.map((v) => [v, new Set(model.neighbors[v])]));
  for (const v of variables) {
    for (const o of neighborSet[v]) {
      if (o === v || !neighborSet[o] || !neighborSet[o].has(v)) throw new Error(`Bad neighbor edge ${v}-${o}`);
    }
  }
  // csp.CSP.consistent: a one-entry partial is a single possible neighbor;
  // otherwise check assigned neighbors in declared order, stopping at a conflict.
  function consistent(v, val, assignment) {
    const keys = [...assignment.keys()];
    if (keys.length === 1) {
      const o = keys[0];
      return !neighborSet[v].has(o) || constraint(v, val, o, assignment.get(o));
    }
    for (const o of variables) {
      if (neighborSet[v].has(o) && assignment.has(o) && !constraint(v, val, o, assignment.get(o))) return false;
    }
    return true;
  }
  // Uncounted helper for the trace: first assigned neighbor in declared order that conflicts.
  function culprit(v, val, assignment) {
    for (const o of variables) {
      if (neighborSet[v].has(o) && assignment.has(o) && !constraint(v, val, o, assignment.get(o))) return o;
    }
    return null;
  }
  return {
    variables: [...variables],
    domains: Object.fromEntries(variables.map((v) => [v, new Set(model.domains[v])])),
    neighbors: Object.fromEntries(variables.map((v) => [v, variables.filter((o) => neighborSet[v].has(o))])),
    consistent,
    culprit,
  };
}

const single = (name, value) => new Map([[name, value]]);

// Returns false on wipeout. `prune(var, val, cause)` records each deletion.
function ac3Core(neighbors, domains, check, prune, emit) {
  for (const v in domains) if (domains[v].size === 0) return false;
  const queue = [];
  const pending = new Set();
  const key = (a, b) => `${a}\u0000${b}`;
  for (const a of Object.keys(neighbors)) for (const b of neighbors[a]) { queue.push([a, b]); pending.add(key(a, b)); }
  let head = 0;
  while (head < queue.length) {
    const [source, target] = queue[head++];
    pending.delete(key(source, target));
    let changed = false;
    const supports = ordered(domains[target]);
    for (const value of ordered(domains[source])) {
      let supported = false;
      for (const other of supports) {
        if (check(source, value, single(target, other))) { supported = true; break; }
      }
      if (!supported) { prune(source, value, { arc: [source, target] }); changed = true; }
    }
    if (changed) {
      if (domains[source].size === 0) { emit?.({ type: 'wipeout', var: source, arc: [source, target] }); return false; }
      for (const other of neighbors[source]) {
        if (other !== target && !pending.has(key(other, source))) { queue.push([other, source]); pending.add(key(other, source)); }
      }
    }
  }
  return true;
}

export function ac3(csp, domains = null) {
  const current = Object.fromEntries(csp.variables.map((v) => [v, new Set(domains ? domains[v] : csp.domains[v])]));
  const stats = { consistent: true, domains: current, constraint_checks: 0, values_pruned: 0 };
  const check = (v, val, partial) => { stats.constraint_checks += 1; return csp.consistent(v, val, partial); };
  const prune = (v, val) => { current[v].delete(val); stats.values_pruned += 1; };
  stats.consistent = ac3Core(csp.neighbors, current, check, prune, null);
  return stats;
}

export function backtrack(csp, {
  select = 'static', order = 'static', infer = 'none', count_all = false,
  onEvent = null, maxAssignments = Infinity, value_orderer = null,
} = {}) {
  if (value_orderer && order !== 'static') throw new Error('Use order=static with a value_orderer');
  if (!['static', 'mrv', 'mrv+degree'].includes(select) || !['static', 'lcv'].includes(order) || !['none', 'fc', 'mac'].includes(infer)) {
    throw new Error('Unknown configuration');
  }
  const stats = { solved: false, solution: null, backtracks: 0, assignments: 0, constraint_checks: 0, values_pruned: 0, solution_count: 0, status: 'unsatisfiable', complete: false };
  const assignment = new Map();
  const domains = Object.fromEntries(csp.variables.map((v) => [v, new Set(csp.domains[v])]));
  const { neighbors } = csp;
  // After the first solution (first-solution mode) the unwinding is bookkeeping, not search: stay silent.
  let silent = false;
  const emit = onEvent ? (e) => { if (!silent) onEvent({ ...e, counters: snapshot() }); } : null;
  function snapshot() {
    return { backtracks: stats.backtracks, assignments: stats.assignments, constraint_checks: stats.constraint_checks, values_pruned: stats.values_pruned };
  }
  class Limit extends Error {}
  const check = (v, val, partial) => { stats.constraint_checks += 1; return csp.consistent(v, val, partial); };

  function chooseVariable() {
    const unassigned = csp.variables.filter((v) => !assignment.has(v));
    if (select === 'static') return { name: unassigned[0], sizes: null };
    let best = null, bestKey = null;
    const sizes = {};
    for (const v of unassigned) {
      let size = 0;
      for (const val of ordered(domains[v])) if (check(v, val, assignment)) size += 1;
      let degree = 0;
      if (select === 'mrv+degree') for (const o of neighbors[v]) if (!assignment.has(o)) degree += 1;
      sizes[v] = { size, degree };
      // Python's min() keeps the first minimal key: (size, -degree).
      if (bestKey === null || size < bestKey[0] || (size === bestKey[0] && -degree < bestKey[1])) { best = v; bestKey = [size, -degree]; }
    }
    return { name: best, sizes };
  }

  function candidateValues(name) {
    const values = ordered(domains[name]);
    if (value_orderer) {
      // Same contract as Python: return an exact permutation of the candidates.
      const proposed = [...value_orderer(name, new Map(assignment), domains, values.slice())];
      const same = proposed.length === values.length && new Set(proposed).size === values.length && proposed.every((x) => domains[name].has(x));
      if (!same) throw new Error('Value orderer must return an exact candidate permutation');
      emit?.({ type: 'order', var: name, values: proposed, manual: true });
      return proposed;
    }
    if (order === 'lcv') {
      const score = new Map();
      for (const value of values) {
        let conflicts = 0;
        for (const o of neighbors[name]) {
          if (assignment.has(o)) continue;
          for (const c of ordered(domains[o])) if (!check(o, c, single(name, value))) conflicts += 1;
        }
        score.set(value, conflicts);
      }
      values.sort((a, b) => score.get(a) - score.get(b)); // stable, like list.sort
      emit?.({ type: 'lcv', var: name, values: values.slice(), scores: Object.fromEntries(values.map((x) => [x, score.get(x)])) });
    }
    return values;
  }

  function inferDomains(name, value, prune) {
    if (infer === 'mac') return ac3Core(neighbors, domains, check, prune, emit);
    if (infer === 'fc') {
      for (const o of neighbors[name]) {
        if (assignment.has(o)) continue;
        for (const c of ordered(domains[o])) {
          if (!check(o, c, single(name, value))) prune(o, c, { by: name });
        }
        if (domains[o].size === 0) { emit?.({ type: 'wipeout', var: o, by: name }); return false; }
      }
    }
    return true;
  }

  function visit(depth) {
    if (assignment.size === csp.variables.length) {
      stats.solution_count += 1;
      if (stats.solution === null) stats.solution = Object.fromEntries(assignment);
      emit?.({ type: 'solution', assignment: Object.fromEntries(assignment) });
      if (!count_all) silent = true;
      return true;
    }
    const { name, sizes } = chooseVariable();
    emit?.({ type: 'select', var: name, depth, sizes });
    let found = false;
    for (const value of candidateValues(name)) {
      if (stats.assignments >= maxAssignments) throw new Limit();
      stats.assignments += 1;
      if (!check(name, value, assignment)) {
        emit?.({ type: 'reject', var: name, value, culprit: csp.culprit(name, value, assignment) });
        continue;
      }
      // assigned(): singleton restriction, pruning trail, restore in reverse order.
      const prior = domains[name];
      assignment.set(name, value);
      domains[name] = new Set([value]);
      emit?.({ type: 'assign', var: name, value, depth });
      const removed = [];
      const prune = (o, c, cause) => {
        domains[o].delete(c);
        removed.push([o, c]);
        stats.values_pruned += 1;
        emit?.({ type: 'prune', var: o, value: c, cause: { assigned: name, value, ...cause } });
      };
      let ok;
      try {
        ok = inferDomains(name, value, prune) && visit(depth + 1);
      } finally {
        for (let i = removed.length - 1; i >= 0; i--) {
          const [o, c] = removed[i];
          domains[o].add(c);
          emit?.({ type: 'restore', var: o, value: c, cause: { assigned: name, value } });
        }
        domains[name] = prior;
        assignment.delete(name);
        emit?.({ type: 'unassign', var: name, value });
      }
      if (ok) {
        found = true;
        if (!count_all) return true;
      }
    }
    if (!found) {
      stats.backtracks += 1;
      emit?.({ type: 'backtrack', var: name, depth });
    }
    return found;
  }

  try {
    visit(0);
    stats.complete = true;
    stats.status = stats.solution_count ? 'solved' : 'unsatisfiable';
  } catch (e) {
    if (!(e instanceof Limit)) throw e;
    stats.status = 'limit';
  }
  stats.solved = stats.solution !== null;
  return stats;
}
