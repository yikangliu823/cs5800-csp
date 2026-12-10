// Build demo/index.html: one offline file (HTML + CSS + JS), no network, double-click to open.
//   node demo/build.mjs            (from the repository root)
// Inlines: demo/solver.mjs, demo/trace.mjs, demo/fig.js, results/parity.json (models + Python counters),
// and AE's pure timeline queries (present/shell/timeline-rt.mjs), read verbatim from AE_HOME.
import { readFileSync, writeFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import { dirname, join } from 'node:path';

const HERE = dirname(fileURLToPath(import.meta.url));
const ROOT = join(HERE, '..');
const AE_HOME = process.env.AE_HOME ?? '/home/zbl/文档/project/self项目/agent-skills/Analogy-Engine';

// ES module text -> plain script text (drop imports, drop `export` keywords).
const strip = (src) => src.replace(/^import\s[^;]+;\s*$/gm, '').replace(/^export\s+(?=(async\s+)?function|const|let|class)/gm, '');
const read = (p) => readFileSync(p, 'utf8');

const parity = JSON.parse(read(join(ROOT, 'results/parity.json')));
const instances = parity.map((fx) => ({
  name: fx.instance,
  kind: fx.constraint === 'queens' ? 'queens' : 'coloring',
  model: { variables: fx.variables, domains: fx.domains, neighbors: fx.neighbors, constraint: fx.constraint },
  python: fx.results,
}));

const code = [
  `// --- AE present/shell/timeline-rt.mjs (verbatim, exports stripped) ---`, strip(read(join(AE_HOME, 'present/shell/timeline-rt.mjs'))),
  `// --- demo/solver.mjs ---`, strip(read(join(HERE, 'solver.mjs'))),
  `// --- demo/trace.mjs ---`, strip(read(join(HERE, 'trace.mjs'))),
  `// --- demo/fig.js ---`, read(join(HERE, 'fig.js')),
  `// --- demo/player.js ---`, read(join(HERE, 'player.js')),
].join('\n');

const html = read(join(HERE, 'page.html'))
  .replace('/*INSTANCES*/', () => `const INSTANCES = ${JSON.stringify(instances)};`)
  .replace('/*CODE*/', () => code.replace(/<\/(script)/gi, '<\\/$1'));
writeFileSync(join(HERE, 'index.html'), html);
console.log(`wrote demo/index.html (${(html.length / 1024).toFixed(0)} KB)`);
