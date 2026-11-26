"""Export deterministic reference models and counters for the browser port."""
from dataclasses import asdict
import json
from pathlib import Path
from csp.csp import ordered
from csp.problems import australia,nqueens,triangle2,k4_3color,random_graph
from csp.solver import CONFIGS,backtrack


def main():
    records=[]
    for name,c in [('australia',australia()),('nqueens8',nqueens(8)),('triangle2',triangle2()),('k4',k4_3color()),('random_5_6_3_7',random_graph(5,6,3,7))]:
        results={}
        for label,config in CONFIGS.items():
            r=asdict(backtrack(c,**config))
            for field in ['seconds','orderer_seconds']: r.pop(field)
            results[label]=r
        records.append({'instance':name,'variables':c.variables,'domains':{v:ordered(c.domains[v]) for v in c.variables},'neighbors':{v:[w for w in c.variables if w in c.neighbors[v]] for v in c.variables},'constraint':'queens' if name=='nqueens8' else 'different','configs':CONFIGS,'results':results})
    Path('results').mkdir(exist_ok=True)
    Path('results/parity.json').write_text(json.dumps(records,indent=2)+'\n')

if __name__=='__main__': main()
