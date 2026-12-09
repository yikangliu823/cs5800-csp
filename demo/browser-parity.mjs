// Counter parity INSIDE the built page: loads demo/index.html in a headless browser and, for the
// five reference instances × C0–C5, compares the page's own run (final counters, solution, status,
// and the last animated step's counters) with the Python results embedded from results/parity.json.
//   node demo/browser-parity.mjs        (needs Analogy-Engine's headless driver: set AE_HOME)
import { fileURLToPath } from 'node:url';
import { join, dirname } from 'node:path';
const AE_HOME = process.env.AE_HOME ?? '/home/zbl/文档/project/self项目/agent-skills/Analogy-Engine';
const { 驱动 } = await import(join(AE_HOME, 'checks/drive.mjs'));
const page = join(dirname(fileURLToPath(import.meta.url)), 'index.html');
const js = `(() => { const K = ['backtracks','assignments','constraint_checks','values_pruned']; const rows = [];
  for (const inst of INSTANCES) for (const [id, cfg] of Object.entries(CONFIGS)) {
    const r = buildRun(inst, { config: cfg, maxSteps: 1e9 }); const w = inst.python[id];
    const ok = K.every((k) => r.stats[k] === w[k]) && JSON.stringify(r.stats.solution) === JSON.stringify(w.solution) && r.stats.status === w.status;
    const last = r.steps.at(-1).counters;
    rows.push({ instance: inst.name, config: id, ok, trace: K.every((k) => last[k] === w[k]) }); }
  return JSON.stringify(rows); })()`;
const r = await 驱动(page, [['wait', 400], ['eval', js]], { 超时ms: 5 * 60_000 });
const raw = JSON.parse(r.evals.at(-1)), rows = typeof raw === 'string' ? JSON.parse(raw) : raw;
const bad = rows.filter((x) => !x.ok || !x.trace);
for (const x of bad) console.log('FAIL', x.instance, x.config, x.ok ? '' : 'final counters/solution/status', x.trace ? '' : 'last step counters');
console.log(bad.length ? `FAIL: ${bad.length}/${rows.length}` : `PASS: ${rows.length}/${rows.length} runs inside the page equal the Python reference`);
process.exit(bad.length ? 1 : 0);
