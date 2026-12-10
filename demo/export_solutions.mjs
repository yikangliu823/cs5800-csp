// Export every solution the JS port produces, for C's independent checker (demo/verify_with_checker.py).
//   node demo/export_solutions.mjs  → results/b_solutions.json
// first: first solution of each instance × C0–C5; all: every solution under count_all (each config);
// scenes: the solution of each guided scene (including the manual branch).
import { readFileSync, writeFileSync } from 'node:fs';
import { CONFIGS, backtrack, makeCSP } from './solver.mjs';
import { buildRun } from './trace.mjs';

const fixtures = JSON.parse(readFileSync(new URL('../results/parity.json', import.meta.url)));
const out = { first: [], all: [], scenes: [] };
for (const fx of fixtures) {
  const csp = makeCSP(fx);
  for (const [id, cfg] of Object.entries(CONFIGS)) {
    const r = backtrack(csp, cfg);
    out.first.push({ instance: fx.instance, config: id, status: r.status, solution: r.solution });
    const sols = [];
    const e = backtrack(csp, { ...cfg, count_all: true, onEvent: (ev) => { if (ev.type === 'solution') sols.push(ev.assignment); } });
    out.all.push({ instance: fx.instance, config: id, count: e.solution_count, solutions: sols });
  }
}
// Guided scenes (same definitions as player.js).
const byName = Object.fromEntries(fixtures.map((f) => [f.instance, { name: f.instance, kind: f.constraint === 'queens' ? 'queens' : 'coloring', model: f }]));
const SCENES = [
  ['fc-early', 'australia', { select: 'static', order: 'static', infer: 'fc' }, { var: 'Q', order: [2, 0, 1] }],
  ['no-fc-late', 'australia', { select: 'static', order: 'static', infer: 'none' }, { var: 'Q', order: [2, 0, 1] }],
  ['triangle', 'triangle2', { select: 'mrv+degree', order: 'static', infer: 'mac' }, null],
  ['mrv-degree', 'australia', { select: 'mrv+degree', order: 'static', infer: 'fc' }, null],
  ['lcv-queens', 'nqueens8', { select: 'mrv+degree', order: 'lcv', infer: 'fc' }, null],
  ['queens-fc', 'nqueens8', { select: 'mrv+degree', order: 'static', infer: 'fc' }, null],
];
for (const [id, inst, config, manual] of SCENES) {
  const r = buildRun(byName[inst], { config, manual, maxSteps: 1e9 });
  out.scenes.push({ scene: id, instance: inst, status: r.stats.status, solution: r.stats.solution });
}
writeFileSync(new URL('../results/b_solutions.json', import.meta.url), JSON.stringify(out) + '\n');
console.log(`wrote results/b_solutions.json: ${out.first.length} first solutions, ${out.all.reduce((n, x) => n + x.solutions.length, 0)} enumerated, ${out.scenes.length} scenes`);
