"""Run the fixed E1 matrix with cooperative and process-level deadlines."""
import argparse
import csv
from dataclasses import asdict
from datetime import datetime, timezone
import hashlib
import json
import multiprocessing as mp
from pathlib import Path
import platform
import subprocess
from time import perf_counter
from csp.problems import australia, nqueens, sudoku, usa48
from csp.solver import backtrack, CONFIGS

CSV_FIELDS=['instance','n','select','order','infer','seed','solved','backtracks','assignments','constraint_checks','values_pruned','seconds']
STATUS_FIELDS=['instance','select','order','infer','seed','status','complete','solution_count','validated','error']


def instances():
    for n in [8,12,16,20,25,30]: yield f'nqueens_{n}',n,('queens',n)
    for level in ['easy','hard']:
        for i in range(3): yield f'sudoku_{level}_{i+1}',81,('sudoku',level,i)
    yield 'australia',7,('australia',)
    yield 'usa48',48,('usa48',)


def make(spec):
    if spec[0]=='queens': return nqueens(spec[1])
    if spec[0]=='sudoku': return sudoku(spec[1],index=spec[2])
    if spec[0]=='australia': return australia()
    if spec[0]=='usa48': return usa48()
    raise ValueError('Unknown instance')


def validate(model, solution):
    """Structural validation outside counters; C supplies independent verification."""
    if solution is None: return None
    return (set(solution)==set(model.variables)
            and all(solution[v] in model.domains[v] for v in model.variables)
            and all(model.constraint(v,solution[v],w,solution[w])
                    for v in model.variables for w in model.neighbors[v]))


def _worker(pipe,spec,config,timeout,seed):
    try:
        model=make(spec)
        result=backtrack(model,timeout=timeout,seed=seed,**config)
        valid=validate(model,result.solution)
        if valid is False: raise RuntimeError('Invalid solver solution')
        pipe.send({'stats':asdict(result),'validated':valid,'error':''})
    except Exception as exc:
        pipe.send({'stats':None,'validated':False,'error':repr(exc)})
    finally: pipe.close()


def isolated(spec,config,timeout,seed):
    context=mp.get_context('spawn')
    receive,send=context.Pipe(duplex=False)
    process=context.Process(target=_worker,args=(send,spec,config,timeout,seed))
    started=perf_counter(); process.start(); send.close()
    try:
        if receive.poll(timeout+5):
            try: return receive.recv()
            except EOFError: return {'stats':None,'validated':False,'error':'Worker exited without result'}
        return {'stats':None,'validated':None,'error':'hard_timeout','elapsed':perf_counter()-started}
    finally:
        if process.is_alive(): process.terminate()
        process.join(); receive.close()


def run(output, timeout=10, only=None, seed=0):
    output=Path(output); output.mkdir(parents=True,exist_ok=True)
    started=datetime.now(timezone.utc).isoformat()
    try: revision=subprocess.check_output(['git','rev-parse','HEAD'],text=True,stderr=subprocess.DEVNULL).strip()
    except subprocess.CalledProcessError: revision='uncommitted'
    hashes={str(p):hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(Path('csp').rglob('*')) if p.is_file() and p.suffix in ('.py','.json')}
    with (output/'e1_ablation.csv').open('w',newline='') as f, (output/'e1_status.csv').open('w',newline='') as sf, (output/'e1_solutions.jsonl').open('w') as solutions:
        writer=csv.DictWriter(f,fieldnames=CSV_FIELDS); writer.writeheader()
        statuses=csv.DictWriter(sf,fieldnames=STATUS_FIELDS); statuses.writeheader()
        for name,n,spec in instances():
            if only and name not in only: continue
            for label,config in CONFIGS.items():
                record=isolated(spec,config,timeout,seed)
                stats=record['stats']; key={'instance':name,**config,'seed':seed}
                if stats is None:
                    row={**key,'n':n,'seconds':record.get('elapsed','')}
                    status={**key,'status':'timeout' if record['error']=='hard_timeout' else 'error','complete':False,'validated':record['validated'],'error':record['error']}
                else:
                    row={**key,'n':n,**{k:stats[k] for k in CSV_FIELDS if k in stats}}
                    status={**key,**{k:stats[k] for k in ['status','complete','solution_count']},'validated':record['validated'],'error':''}
                    solutions.write(json.dumps({**key,'solution':stats['solution']})+'\n'); solutions.flush()
                writer.writerow(row); statuses.writerow(status); f.flush(); sf.flush()
                print(name,label,status['status'],flush=True)
    metadata={'started_utc':started,'finished_utc':datetime.now(timezone.utc).isoformat(),'python':platform.python_version(),'platform':platform.platform(),'processor':platform.processor(),'revision':revision,'source_sha256':hashes,'timeout_seconds':timeout,'watchdog_grace_seconds':5,'seed':seed,'count_all':False,'repetitions':1}
    (output/'e1_metadata.json').write_text(json.dumps(metadata,indent=2)+'\n')


def plot(output):
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    output=Path(output)
    with (output/'e1_ablation.csv').open() as f: rows=list(csv.DictReader(f))
    with (output/'e1_status.csv').open() as f: states=list(csv.DictReader(f))
    def key(r): return tuple(r[k] for k in ['instance','select','order','infer','seed'])
    by_key={key(s):s for s in states}
    data={}
    for r in rows:
        label=next(k for k,v in CONFIGS.items() if all(r[x]==v[x] for x in v))
        data[r['instance'],label]=(r,by_key[key(r)])
    names=list(dict.fromkeys(r['instance'] for r in rows))
    fig,axes=plt.subplots(4,4,figsize=(14,11),layout='constrained')
    for ax,name in zip(axes.flat,names):
        for i,label in enumerate(CONFIGS):
            row,state=data[name,label]
            if state['complete']=='True':
                value=int(row['backtracks'])+1
                ax.bar(i,value,color=f'C{i}')
                ax.text(i,value,str(value-1),ha='center',va='bottom',fontsize=7)
            else:
                ax.text(i,1,'T' if state['status']=='timeout' else 'E',ha='center',color='crimson',fontweight='bold')
        ax.set_title(name,fontsize=10); ax.set_xticks(range(6),CONFIGS,fontsize=8)
        ax.set_yscale('log'); ax.set_ylim(bottom=.7); ax.set_ylabel('Backtracks + 1',fontsize=8)
    for ax in list(axes.flat)[len(names):]: ax.set_visible(False)
    fig.suptitle('E1 incremental ablation | completed runs only\nLog scale uses backtracks + 1; labels show raw counts. T = timeout, E = error.',fontsize=13)
    fig.savefig(output/'e1_ablation.png',dpi=160); plt.close(fig)
    fig,ax=plt.subplots(figsize=(9,5),layout='constrained')
    for label in CONFIGS:
        xs=[]; ys=[]; missing=[]
        for n in [8,12,16,20,25,30]:
            row,state=data.get((f'nqueens_{n}',label),(None,None))
            xs.append(n)
            if state and state['complete']=='True': ys.append(int(row['backtracks'])+1)
            else: ys.append(float('nan')); missing.append(str(n))
        suffix=f" (timeout/missing: {', '.join(missing)})" if missing else ''
        ax.plot(xs,ys,'o-',label=label+suffix,linewidth=1.4)
    ax.set_yscale('log'); ax.set_xticks([8,12,16,20,25,30]); ax.set_xlabel('Number of queens')
    ax.set_ylabel('Backtracks + 1 (log scale)'); ax.set_title('N-Queens scaling | gaps are incomplete runs')
    ax.legend(fontsize=8); ax.grid(alpha=.2)
    fig.savefig(output/'e1_nqueens.png',dpi=160); plt.close(fig)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--timeout',type=float,default=10)
    parser.add_argument('--output',type=Path,default=Path('results'))
    parser.add_argument('--plot-only',action='store_true')
    args=parser.parse_args()
    if not args.plot_only: run(args.output,args.timeout)
    try: plot(args.output)
    except ImportError: print('Plots require: python -m pip install -r requirements.txt')

if __name__=='__main__': main()
