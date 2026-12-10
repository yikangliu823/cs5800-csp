// Counter parity: the JS port must reproduce results/parity.json exactly,
// and the known-answer counts (8 queens = 92, Australia = 18, triangle/K4 = 0).
// Run: node demo/parity.test.mjs   (from the repository root)
import { readFileSync, writeFileSync } from 'node:fs';
import { CONFIGS, backtrack, makeCSP, ac3 } from './solver.mjs';

const fixtures = JSON.parse(readFileSync(new URL('../results/parity.json', import.meta.url)));
const FIELDS = ['backtracks', 'assignments', 'constraint_checks', 'values_pruned', 'solution_count', 'status', 'solved'];
let failures = 0;
const rows = [];
for (const fx of fixtures) {
  const csp = makeCSP(fx);
  for (const [label, cfg] of Object.entries(CONFIGS)) {
    const got = backtrack(csp, cfg);
    const want = fx.results[label];
    const diffs = FIELDS.filter((f) => got[f] !== want[f]);
    if (JSON.stringify(got.solution) !== JSON.stringify(want.solution)) diffs.push('solution');
    rows.push({ instance: fx.instance, config: label, js: FIELDS.slice(0, 4).map((f) => got[f]).join('/'), py: FIELDS.slice(0, 4).map((f) => want[f]).join('/'), ok: diffs.length ? 'DIFF ' + diffs.join(',') : 'equal' });
    if (diffs.length) failures += 1;
  }
}
console.table(rows);

// --write: the JS port's own measurements in the shared 12-column format (results/b_parity.csv).
if (process.argv.includes('--write')) {
  const head = 'instance,n,select,order,infer,seed,solved,backtracks,assignments,constraint_checks,values_pruned,seconds';
  const lines = [head];
  for (const fx of fixtures) {
    const csp = makeCSP(fx);
    for (const cfg of Object.values(CONFIGS)) {
      const t0 = performance.now(); const r = backtrack(csp, cfg); const sec = (performance.now() - t0) / 1000;
      lines.push([fx.instance, fx.variables.length, cfg.select, cfg.order, cfg.infer, 0, r.solved ? 'True' : 'False', r.backtracks, r.assignments, r.constraint_checks, r.values_pruned, sec.toFixed(6)].join(','));
    }
  }
  writeFileSync(new URL('../results/b_parity.csv', import.meta.url), lines.join('\n') + '\n');
  console.log(`wrote results/b_parity.csv (${lines.length - 1} rows)`);
}

// Trace must not perturb counters.
for (const fx of fixtures) {
  const csp = makeCSP(fx);
  for (const cfg of Object.values(CONFIGS)) {
    const a = backtrack(csp, cfg), b = backtrack(csp, { ...cfg, onEvent: () => {} });
    if (JSON.stringify(a) !== JSON.stringify(b)) { failures += 1; console.log('trace changed counters', fx.instance, cfg); }
  }
}

const byName = Object.fromEntries(fixtures.map((f) => [f.instance, makeCSP(f)]));
const known = [['nqueens8', 92], ['australia', 18], ['triangle2', 0], ['k4', 0]];
for (const [name, count] of known) {
  for (const [label, cfg] of Object.entries(CONFIGS)) {
    const got = backtrack(byName[name], { ...cfg, count_all: true }).solution_count;
    if (got !== count) { failures += 1; console.log(`count_all ${name} ${label}: ${got} != ${count}`); }
  }
}
const tri = ac3(byName.triangle2);
if (!(tri.consistent && tri.values_pruned === 0)) { failures += 1; console.log('triangle AC-3 should prune 0 and stay consistent', tri); }

console.log(failures ? `FAIL: ${failures} mismatches` : `PASS: ${rows.length} parity rows, ${known.length * 6} enumeration checks, triangle AC-3`);
process.exit(failures ? 1 : 0);
