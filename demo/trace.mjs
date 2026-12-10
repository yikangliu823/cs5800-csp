// Solver events -> visual steps (with full state snapshots) -> AE-format timeline.
// Pure module; inlined into the page by build.mjs. Depends only on solver.mjs.
//
// A step is one thing the reader should see: a heuristic choice (MRV / degree
// picks a variable, LCV orders its values), an assignment, a rejected value,
// one pruned value, a wipeout, one restored value, an unassignment, a backtrack.
// Each step carries the state AFTER it, so the picture at any time is a pure
// function of (step index, progress inside the transition).

import { backtrack, makeCSP, ac3 } from './solver.mjs';

export const COLOR_NAMES = ['red', 'green', 'blue', 'yellow'];

export function valueName(inst, v) {
  return inst.kind === 'queens' ? `row ${v + 1}` : (COLOR_NAMES[v] ?? String(v));
}

const BASE_MS = {
  assign: 750, reject: 650, prune: 650, wipeout: 1500, restore: 520,
  unassign: 450, backtrack: 900, solution: 1200, start: 900, ac3: 2200, select: 1700, lcv: 1800,
};
const GAP_MS = 140;

function describe(inst, e, ctx) {
  const vn = (v) => valueName(inst, v);
  const pair = (x, v) => `${x} = ${vn(v)}`;
  switch (e.type) {
    case 'start': return `Start: every variable has its full domain. ${ctx.manual ? 'Manual branch: Q tries blue before red.' : ''}`.trim();
    case 'assign': return `Assign ${pair(e.var, e.value)}${ctx.manualVar === e.var ? ' (manual choice)' : ''}. Its own domain shrinks to {${vn(e.value)}} while it is assigned.`;
    case 'reject': return `Try ${pair(e.var, e.value)}: it clashes with ${e.culprit} = ${vn(ctx.assignment[e.culprit])}. Try the next value.`;
    case 'prune': return e.cause.arc
      ? `Arc consistency (${e.cause.arc[0]} → ${e.cause.arc[1]}): ${vn(e.value)} for ${e.var} has no support left, so it is removed. Cause: ${pair(e.cause.assigned, e.cause.value)}.`
      : `Forward checking: ${pair(e.cause.assigned, e.cause.value)} removes ${vn(e.value)} from ${e.var}'s domain.`;
    case 'wipeout': return `${e.var} has no values left. The dead end is found now, before ${e.var}'s own turn comes. Undo the last assignment.`;
    case 'restore': return `Undoing ${pair(e.cause.assigned, e.cause.value)}: put ${vn(e.value)} back into ${e.var}'s domain (it was removed because of ${pair(e.cause.assigned, e.cause.value)}).`;
    case 'unassign': return `${e.var} = ${vn(e.value)} is withdrawn. Everything it caused has been put back.`;
    case 'backtrack': return e.root
      ? `Every value of ${e.var} failed, and ${e.var} is the first variable: the search is exhausted. This problem has no solution.`
      : `Every value of ${e.var} failed. Backtrack: the previous variable must change.`;
    case 'ac3': return `AC-3 alone, before any assignment: ${e.pruned} values removed, ${e.consistent ? 'no domain is empty' : 'a domain became empty'} (${e.checks} support checks, counted separately). ${e.consistent && e.pruned === 0 ? 'Every value has a support on every edge, yet that does not prove a solution exists.' : ''}`.trim();
    case 'select': return explainSelect(e, ctx);
    case 'lcv': return explainLcv(e, vn);
    case 'solution': return `Solution: ${Object.entries(e.assignment).map(([x, v]) => pair(x, v)).join(', ')}.`;
    default: return e.type;
  }
}

const list = (xs) => (xs.length <= 2 ? xs.join(' and ') : `${xs.slice(0, -1).join(', ')} and ${xs.at(-1)}`);
const plural = (n, w) => `${n} ${w}${n === 1 ? '' : 's'}`;

// Why MRV (and degree) picked this variable. Ties are resolved exactly as the solver does:
// fewest legal values, then most unassigned neighbors (mrv+degree), then declared order.
export function selectReason(sizes, chosen, select) {
  const vars = Object.keys(sizes);
  const min = Math.min(...vars.map((v) => sizes[v].size));
  const fewest = vars.filter((v) => sizes[v].size === min);
  if (fewest.length === 1) return { rule: 'mrv', fewest, top: fewest };
  if (select !== 'mrv+degree') return { rule: 'order', fewest, top: fewest };
  const maxDeg = Math.max(...fewest.map((v) => sizes[v].degree));
  const top = fewest.filter((v) => sizes[v].degree === maxDeg);
  return { rule: top.length === 1 ? 'degree' : 'order', fewest, top, maxDeg };
}
function explainSelect(e, ctx) {
  const { sizes, var: x } = e, r = selectReason(sizes, x, ctx.select), k = sizes[x].size;
  const cost = e.checksSpent ? ` Counting legal values cost ${plural(e.checksSpent, 'constraint check')}.` : '';
  if (r.rule === 'mrv') return `Choose the next variable: ${x} has the fewest legal values left (${k}).${cost}`;
  const tie = r.fewest.length === Object.keys(sizes).length ? `All unassigned variables tie at ${plural(k, 'legal value')}` : `${list(r.fewest)} tie at ${plural(k, 'legal value')}`;
  if (r.rule === 'degree') return `Choose the next variable: ${tie}; ${x} has the most unassigned neighbors (${r.maxDeg}), so the degree rule picks it.${cost}`;
  const deg = ctx.select === 'mrv+degree' && r.top.length < r.fewest.length ? `; ${list(r.top)} also tie on unassigned neighbors (${r.maxDeg})` : ctx.select === 'mrv+degree' ? ' and on unassigned neighbors' : '';
  return `Choose the next variable: ${tie}${deg}. ${x} comes first in the declared order.${cost}`;
}
function explainLcv(e, vn) {
  const sc = e.values.map((v) => e.scores[v]);
  const cost = e.checksSpent ? ` (${plural(e.checksSpent, 'constraint check')})` : '';
  if (sc.every((x) => x === sc[0])) return `Order ${e.var}'s values by how many options each would take from its neighbors${cost}: every value removes ${sc[0]}, a tie, so the default order stays.`;
  return `Order ${e.var}'s values by how many options each would take from its neighbors${cost}: ${e.values.map((v) => `${vn(v)}: ${e.scores[v]}`).join(', ')}. Try ${vn(e.values[0])} first: it leaves the neighbors the most choice.`;
}

// inst: { name, kind: 'coloring'|'queens', model (parity-style json) }
// options: { config: {select, order, infer}, manual: null | { var, order: [values] }, maxSteps }
export function buildRun(inst, { config, manual = null, maxSteps = 6000, preAC3 = false } = {}) {
  const csp = makeCSP(inst.model);
  const events = [];
  const value_orderer = manual ? (v, a, d, c) => (v === manual.var ? manual.order.filter((x) => c.includes(x)).concat(c.filter((x) => !manual.order.includes(x))) : c) : null;
  const stats = backtrack(csp, { ...config, value_orderer, onEvent: (e) => events.push(e), maxAssignments: 20000 });

  // State that the steps snapshot.
  const status = {}; // var -> value -> null | { by, byValue, step, arc }
  for (const v of csp.variables) { status[v] = {}; for (const x of inst.model.domains[v]) status[v][x] = null; }
  const assignment = {};
  const stack = []; // [{ var, value, removed: [{var, value, restored}] }]
  let counters = { backtracks: 0, assignments: 0, constraint_checks: 0, values_pruned: 0 };
  const steps = [];
  const snap = () => ({
    status: JSON.parse(JSON.stringify(status)),
    assignment: { ...assignment },
    stack: stack.map((f) => ({ ...f, removed: f.removed.map((r) => ({ ...r })) })),
    counters: { ...counters },
  });
  const ctx = { manual: !!manual, manualVar: manual?.var, assignment, select: config.select };
  let lastSelect = null, prevChecks = 0;
  steps.push({ type: 'start', caption: describe(inst, { type: 'start' }, ctx), ...snap() });
  if (preAC3) {
    // Separate, uncounted demonstration: AC-3 on the untouched problem (C's propagation-only experiment).
    const r = ac3(csp);
    const e = { type: 'ac3', pruned: r.values_pruned, consistent: r.consistent, checks: r.constraint_checks };
    steps.push({ ...e, caption: describe(inst, e, ctx), ...snap() });
  }
  let truncated = false;
  for (const e of events) {
    if (steps.length >= maxSteps) { truncated = true; break; }
    counters = e.counters;
    const checksSpent = e.counters.constraint_checks - prevChecks;
    prevChecks = e.counters.constraint_checks;
    let step = null;
    switch (e.type) {
      case 'select':
        if (!e.sizes) break; // static selection: nothing to explain
        lastSelect = { var: e.var, sizes: e.sizes, reason: selectReason(e.sizes, e.var, config.select) };
        step = { type: 'select', var: e.var, sizes: e.sizes, reason: lastSelect.reason, checksSpent };
        break;
      case 'lcv':
        step = { type: 'lcv', var: e.var, values: e.values, scores: e.scores, choice: lastSelect?.var === e.var ? lastSelect : null, checksSpent };
        break;
      case 'assign':
        assignment[e.var] = e.value;
        stack.push({ var: e.var, value: e.value, removed: [] });
        step = { type: 'assign', var: e.var, value: e.value };
        break;
      case 'reject':
        step = { type: 'reject', var: e.var, value: e.value, culprit: e.culprit };
        break;
      case 'prune': {
        status[e.var][e.value] = { by: e.cause.assigned, byValue: e.cause.value, step: steps.length, arc: e.cause.arc ?? null };
        stack.at(-1).removed.push({ var: e.var, value: e.value, restored: false });
        step = { type: 'prune', var: e.var, value: e.value, cause: e.cause };
        break;
      }
      case 'wipeout':
        step = { type: 'wipeout', var: e.var, by: e.by ?? null };
        break;
      case 'restore': {
        status[e.var][e.value] = null;
        const r = stack.at(-1).removed.findLast((x) => x.var === e.var && x.value === e.value && !x.restored);
        if (r) r.restored = true;
        step = { type: 'restore', var: e.var, value: e.value, cause: e.cause };
        break;
      }
      case 'unassign':
        delete assignment[e.var];
        stack.pop();
        step = { type: 'unassign', var: e.var, value: e.value };
        break;
      case 'backtrack':
        step = { type: 'backtrack', var: e.var, root: e.depth === 0 };
        break;
      case 'solution':
        step = { type: 'solution', assignment: e.assignment };
        break;
      default:
        break; // select / order / lcv: folded into the next visible step
    }
    if (step) steps.push({ ...step, caption: describe(inst, { ...e, ...step }, ctx), ...snap() });
  }
  return { inst, config, manual, stats, steps, truncated, variables: csp.variables, neighbors: csp.neighbors };
}

// AE timeline format (present/shell/timeline-rt.mjs): { 事件, 段, 总长, 快进 }.
// Model time = step number, so the time label can read "step k".
export function buildTimeline(run, { speedScale = 1 } = {}) {
  const 段 = [], 事件 = [];
  let p = 0;
  const still = (len, t0, t1, i) => { 段.push({ 类: '静', 呈现起: p, 呈现止: p + len, 模型起: t0, 模型止: t1, 倍率: (t1 - t0) / len, 步: i }); p += len; };
  still(500, 0, 0, 0);
  run.steps.forEach((s, i) => {
    const len = Math.round(BASE_MS[s.type] * speedScale);
    段.push({ 类: '过渡', 事件: i, 种类: s.type, 呈现起: p, 时长: len, 呈现止: p + len, 模型起: i });
    p += len;
    still(i === run.steps.length - 1 ? 1200 : GAP_MS, i, i === run.steps.length - 1 ? i : i + 1, i + 1);
    事件.push({ 类: s.type, 拍: i, 说明全: `Step ${i} · ${s.caption}`, 说明简: s.caption });
  });
  return { 事件, 段, 总长: p, 快进: { 倍率: 1 } };
}

// Counters as AE readouts (TL.读数): each changes halfway through its step's transition.
export const COUNTER_NAMES = [['backtracks', 'Backtracks'], ['assignments', 'Assignments'], ['constraint_checks', 'Constraint checks'], ['values_pruned', 'Values pruned']];
export function buildReadouts(run, TL) {
  const starts = TL.段.filter((s) => s.类 === '过渡');
  return COUNTER_NAMES.map(([key, label]) => {
    const 变化 = [{ p: 0, m: 0, 词: null, 值: 0, 斜: 0 }];
    run.steps.forEach((s, i) => {
      const v = s.counters[key];
      if (v !== 变化.at(-1).值) 变化.push({ p: starts[i].呈现起 + starts[i].时长 * 0.5, m: i, 词: null, 值: v, 斜: 0 });
    });
    return { 名: label, 单位: '', 概念变量: [key], 值名: '', 小数: 0, 变化 };
  });
}
