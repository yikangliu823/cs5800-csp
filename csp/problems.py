"""Reproducible CSP instances. Dataset provenance: docs/DATA.md."""
import itertools
import json
from pathlib import Path
import random
from .csp import CSP


def graph_coloring(variables, edges, k):
    if type(k) is not int or k<1: raise ValueError('k must be positive')
    variables=list(variables); neighbors={v:set() for v in variables}
    for a,b in edges:
        if a not in neighbors or b not in neighbors or a==b: raise ValueError('Invalid edge')
        neighbors[a].add(b); neighbors[b].add(a)
    return CSP(variables,{v:set(range(k)) for v in variables},neighbors,metadata={'family':'coloring'})


def australia():
    return graph_coloring(['WA','NT','Q','SA','NSW','V','T'],
        [('WA','NT'),('WA','SA'),('NT','SA'),('NT','Q'),('SA','Q'),('SA','NSW'),('SA','V'),('Q','NSW'),('NSW','V')],3)


def nqueens(n):
    if type(n) is not int or n<1: raise ValueError('n must be positive')
    vs=[f'Q{i}' for i in range(n)]; positions={v:i for i,v in enumerate(vs)}
    return CSP(vs,{v:set(range(n)) for v in vs},{v:set(vs)-{v} for v in vs},
        lambda x,a,y,b: a!=b and abs(a-b)!=abs(positions[x]-positions[y]),{'family':'nqueens','n':n})


def random_graph(n,m,k,seed=0):
    if type(n) is not int or type(m) is not int or n<0 or not 0<=m<=n*(n-1)//2:
        raise ValueError('Require n >= 0 and 0 <= m <= n(n-1)/2')
    vs=[f'v{i}' for i in range(n)]
    return graph_coloring(vs,random.Random(seed).sample(list(itertools.combinations(vs,2)),m),k)


def triangle2():
    return graph_coloring(['A','B','C'],itertools.combinations(['A','B','C'],2),2)


def k4_3color():
    return graph_coloring(['A','B','C','D'],itertools.combinations(['A','B','C','D'],2),3)


def sudoku_grid(grid,box=3):
    size=box*box
    if box not in (2,3): raise ValueError('Supported boxes are 2 and 3')
    grid=''.join(str(grid).split())
    if len(grid)!=size*size or any(c not in '0.'+''.join(map(str,range(1,size+1))) for c in grid):
        raise ValueError('Invalid Sudoku grid')
    vs=[f'r{r}c{c}' for r in range(size) for c in range(size)]
    positions={v:divmod(i,size) for i,v in enumerate(vs)}
    def adjacent(v,w):
        r,c=positions[v]; s,d=positions[w]
        return v!=w and (r==s or c==d or (r//box,c//box)==(s//box,d//box))
    return CSP(vs,{v:set(range(1,size+1)) if grid[i] in '0.' else {int(grid[i])} for i,v in enumerate(vs)},
        {v:{w for w in vs if adjacent(v,w)} for v in vs},metadata={'family':'sudoku','box':box,'grid':grid})


def sudoku(level='easy', *, index=0):
    if level not in ('easy','hard') or type(index) is not int or not 0<=index<3:
        raise ValueError('Use easy/hard and index 0, 1 or 2')
    data=json.loads((Path(__file__).parent/'data/sudoku.json').read_text())
    return sudoku_grid(data[level][index])


def sudoku4():
    return sudoku_grid('1004041001404001',box=2)


def usa48():
    # Shared boundaries; point-only Four Corners contacts excluded.
    spec='''AL: FL GA MS TN; AZ: CA NM NV UT; AR: LA MS MO OK TN TX;
    CA: NV OR; CO: KS NE NM OK UT WY; CT: MA NY RI; DE: MD NJ PA;
    FL: GA; GA: NC SC TN; ID: MT NV OR UT WA WY; IL: IN IA KY MO WI;
    IN: KY MI OH; IA: MN MO NE SD WI; KS: MO NE OK; KY: MO OH TN VA WV;
    LA: MS TX; ME: NH; MD: PA VA WV; MA: NH NY RI VT; MI: OH WI;
    MN: ND SD WI; MS: TN; MO: NE OK TN; MT: ND SD WY; NE: SD WY;
    NV: OR UT; NH: VT; NJ: NY PA; NM: OK TX; NY: PA VT; NC: SC TN VA;
    ND: SD; OH: PA WV; OK: TX; OR: WA; PA: WV; SD: WY; TN: VA;
    UT: WY; VA: WV; WA: ; WI: ; WV: ; WY: ; RI: ; SC: ; TX: ; VT: '''
    edges=[]; vs=set()
    for part in spec.split(';'):
        v,rest=part.strip().split(':'); vs.add(v)
        for w in rest.split(): vs.add(w); edges.append((v,w))
    return graph_coloring(sorted(vs),edges,4)
