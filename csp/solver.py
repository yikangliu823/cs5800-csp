"""Deterministic backtracking, forward checking and AC-3."""
from collections import deque
from dataclasses import dataclass
from time import perf_counter
from types import MappingProxyType
import math
import random
from .csp import ordered

CONFIGS = {
    'C0': dict(select='static', order='static', infer='none'),
    'C1': dict(select='mrv', order='static', infer='none'),
    'C2': dict(select='mrv+degree', order='static', infer='none'),
    'C3': dict(select='mrv+degree', order='static', infer='fc'),
    'C4': dict(select='mrv+degree', order='static', infer='mac'),
    'C5': dict(select='mrv+degree', order='lcv', infer='mac'),
}

@dataclass
class Stats:
    solved: bool = False
    solution: dict | None = None
    backtracks: int = 0
    assignments: int = 0
    constraint_checks: int = 0
    values_pruned: int = 0
    seconds: float = 0.0
    solution_count: int = 0
    status: str = 'unsatisfiable'
    complete: bool = False
    orderer_calls: int = 0
    orderer_seconds: float = 0.0

@dataclass
class AC3Result:
    consistent: bool
    domains: dict[str, set]
    constraint_checks: int
    values_pruned: int


def _ac3(csp, domains, check, prune, tick, arcs=None):
    ns = {v: [w for w in csp.variables if w in csp.neighbors[v]] for v in csp.variables}
    queue = deque(arcs if arcs is not None else ((v,w) for v in csp.variables for w in ns[v]))
    pending = set(queue)
    if any(not domains[v] for v in csp.variables):
        return False
    while queue:
        tick()
        x,y = queue.popleft(); pending.remove((x,y))
        changed = False
        for a in ordered(domains[x]):
            if not any(check(x,a,{y:b}) for b in ordered(domains[y])):
                prune(x,a); changed = True
        if changed:
            if not domains[x]: return False
            for z in ns[x]:
                if z != y and (z,x) not in pending:
                    queue.append((z,x)); pending.add((z,x))
    return True


def ac3(csp, *, domains=None):
    """Return a pruned COPY. Arc consistency does not establish satisfiability."""
    ds = {v:set(d) for v,d in (csp.domains if domains is None else domains).items()}
    if set(ds) != set(csp.variables) or any(not ds[v] <= csp.domains[v] for v in ds):
        raise ValueError('Domains must be subsets covering exactly all variables')
    stats = Stats()
    def check(v,a,assignment):
        stats.constraint_checks += 1
        return csp.consistent(v,a,assignment)
    def prune(v,a):
        ds[v].remove(a); stats.values_pruned += 1
    ok = _ac3(csp,ds,check,prune,lambda:None)
    return AC3Result(ok,ds,stats.constraint_checks,stats.values_pruned)


def backtrack(csp, *, select='static', order='static', infer='none',
              count_all=False, seed=0, value_orderer=None, timeout=None):
    """Search without mutating the model. See docs/API.md for exact semantics."""
    if select not in ('static','mrv','mrv+degree') or order not in ('static','lcv','random') or infer not in ('none','fc','mac'):
        raise ValueError('Unknown configuration')
    if timeout is not None and (not math.isfinite(timeout) or timeout < 0):
        raise ValueError('Timeout must be finite and nonnegative')
    if value_orderer is not None and (not callable(value_orderer) or order != 'static'):
        raise ValueError('Use order=static with a callable value_orderer')
    stats=Stats(); start=perf_counter()
    deadline=None if timeout is None else start+timeout
    rng=random.Random(seed)
    domains={v:set(csp.domains[v]) for v in csp.variables}
    assignment={}
    ns={v:[w for w in csp.variables if w in csp.neighbors[v]] for v in csp.variables}
    def tick():
        if deadline is not None and perf_counter() >= deadline: raise TimeoutError
    def check(v,a,partial):
        tick(); stats.constraint_checks += 1
        return csp.consistent(v,a,partial)
    def search():
        tick()
        if len(assignment)==len(csp.variables):
            stats.solution_count += 1
            if stats.solution is None: stats.solution=dict(assignment)
            return True
        unassigned=[v for v in csp.variables if v not in assignment]
        if select=='static': var=unassigned[0]
        else:
            sizes={v:sum(check(v,a,assignment) for a in ordered(domains[v])) for v in unassigned}
            var=min(unassigned,key=lambda v:(sizes[v],-sum(w not in assignment for w in ns[v]) if select=='mrv+degree' else 0))
        values=ordered(domains[var])
        if value_orderer is not None:
            snapshot=MappingProxyType({v:frozenset(domains[v]) for v in csp.variables})
            t=perf_counter(); stats.orderer_calls += 1
            try:
                values=list(value_orderer(var,MappingProxyType(dict(assignment)),snapshot,tuple(values)))
            finally: stats.orderer_seconds += perf_counter()-t
            tick()
            if len(values)!=len(domains[var]) or any(type(v) not in (int,str) for v in values) or set(values)!=domains[var]:
                raise ValueError('Value orderer must return an exact candidate permutation')
        elif order=='random': rng.shuffle(values)
        elif order=='lcv':
            scores={a:sum(not check(w,b,{var:a}) for w in ns[var] if w not in assignment for b in ordered(domains[w])) for a in values}
            values.sort(key=lambda a:scores[a])
        found=False
        for val in values:
            tick(); stats.assignments += 1
            if not check(var,val,assignment): continue
            assignment[var]=val
            old=domains[var]; domains[var]={val}
            removed=[]
            def prune(v,a):
                domains[v].remove(a); removed.append((v,a)); stats.values_pruned += 1
            try:
                ok=True
                if infer=='fc':
                    for w in ns[var]:
                        if w in assignment: continue
                        for b in ordered(domains[w]):
                            if not check(w,b,{var:val}): prune(w,b)
                        if not domains[w]: ok=False; break
                elif infer=='mac':
                    # Full queue avoids assuming initial arc consistency of givens.
                    ok=_ac3(csp,domains,check,prune,tick)
                if ok and search():
                    found=True
                    if not count_all: return True
            finally:
                for w,b in reversed(removed): domains[w].add(b)
                domains[var]=old
                del assignment[var]
        if not found: stats.backtracks += 1
        return found
    try:
        search()
        stats.complete=True
        stats.status='solved' if stats.solution_count else 'unsatisfiable'
    except TimeoutError:
        stats.status='timeout'
    finally:
        stats.seconds=perf_counter()-start
        stats.solved=stats.solution is not None
    return stats
