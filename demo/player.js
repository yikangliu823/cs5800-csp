// Player: picks an instance / configuration / scene, rebuilds the run and timeline, and plays it.
// Unlike AE's shell (one timeline baked in at build time), inputs can change at run time.
// Uses AE's pure timeline queries 段序 / 呈现 / 已播事件数 (inlined from timeline-rt.mjs).

const CONFIG_TEXT = {
  C0: 'C0 · plain backtracking', C1: 'C1 · + MRV', C2: 'C2 · + MRV + degree', C3: 'C3 · + forward checking',
  C4: 'C4 · MAC instead of FC', C5: 'C5 · MAC + LCV',
};

function queensModel(n) {
  const variables = Array.from({ length: n }, (_, i) => `Q${i}`);
  return {
    name: n === 8 ? 'nqueens8' : `nqueens${n}`, kind: 'queens',
    model: { variables, domains: Object.fromEntries(variables.map((v) => [v, Array.from({ length: n }, (_, i) => i)])), neighbors: Object.fromEntries(variables.map((v) => [v, variables.filter((o) => o !== v)])), constraint: 'queens' },
    python: n === 8 ? INSTANCES.find((x) => x.name === 'nqueens8').python : null,
  };
}

// Which counters a step changes (AE's cards dim the rest; same idea, per step).
const FOCUS = {
  assign: ['assignments', 'constraint_checks'], reject: ['assignments', 'constraint_checks'],
  prune: ['values_pruned', 'constraint_checks'], restore: ['values_pruned'], wipeout: ['values_pruned'],
  backtrack: ['backtracks'], unassign: [], solution: null, start: null, ac3: [],
  select: ['constraint_checks'], lcv: ['constraint_checks'],
};

const PRESETS = [
  { id: 'australia', label: 'Australia map (3 colors)' },
  { id: 'triangle2', label: 'Triangle, 2 colors (unsolvable)' },
  { id: 'k4', label: 'K4, 3 colors (unsolvable)' },
  { id: 'random_5_6_3_7', label: 'Random graph (5 nodes, 6 edges, 3 colors, seed 7)' },
  { id: 'queens', label: 'N-Queens' },
];

const SCENES = [
  {
    id: 'fc-early', title: 'Forward checking finds the dead end early',
    hint: 'WA = red, NT = green. Then Q is manually tried with blue first. Forward checking removes blue from SA: SA is empty, so this branch fails right away. Watch the gray chips come back one by one when Q = blue is undone.',
    preset: 'australia', config: { select: 'static', order: 'static', infer: 'fc' }, manual: { var: 'Q', order: [2, 0, 1] },
  },
  {
    id: 'no-fc-late', title: 'Without forward checking, the dead end is found late',
    hint: 'Same choices, no forward checking. Nothing is removed in advance, so the search walks into SA and fails there, value by value.',
    preset: 'australia', config: { select: 'static', order: 'static', infer: 'none' }, manual: { var: 'Q', order: [2, 0, 1] },
  },
  {
    id: 'triangle', title: 'Arc consistent, still unsolvable',
    hint: 'Before any assignment, AC-3 removes nothing here: every value has a support on every edge. The triangle still has no 2-coloring. Only search (with MAC) proves it.',
    preset: 'triangle2', config: { select: 'mrv+degree', order: 'static', infer: 'mac' }, manual: null, preAC3: true,
  },
  {
    id: 'mrv-degree', title: 'MRV and degree: why SA goes first',
    hint: 'Before each choice, every unassigned region shows how many legal colors it has left and how many unassigned neighbors. Fewest values wins; a tie goes to the most neighbors; a further tie to the declared order. Counting is not free: watch the constraint checks.',
    preset: 'australia', config: { select: 'mrv+degree', order: 'static', infer: 'fc' }, manual: null,
  },
  {
    id: 'lcv-queens', title: 'LCV: which row to try first',
    hint: 'After a column is chosen, each of its rows shows how many squares it would take away from the other columns. LCV tries the smallest number first, to leave the rest of the board the most room. On the Australia map every color ties, so LCV is shown here.',
    preset: 'queens', n: 8, config: { select: 'mrv+degree', order: 'lcv', infer: 'fc' }, manual: null,
  },
  {
    id: 'queens-fc', title: '8 queens with forward checking',
    hint: 'Each queen grays out the squares it attacks in later columns. Compare the counters with C0 using the configuration menu.',
    preset: 'queens', n: 8, config: { select: 'mrv+degree', order: 'static', infer: 'fc' }, manual: null,
  },
];

(() => {
  const $ = (id) => document.getElementById(id);
  const state = { preset: 'australia', n: 8, configId: 'C3', custom: null, manual: false, scene: null, speed: 1 };
  let run, TL, fig, p = 0, playing = false, last = 0, frame = 0, shownStep = -1, goal = null, lastAsg = null;

  function instanceFor() {
    if (state.preset === 'queens') return queensModel(state.n);
    return INSTANCES.find((x) => x.name === state.preset);
  }
  function currentConfig() { return state.custom ?? CONFIGS[state.configId]; }

  function rebuild({ autoplay = true } = {}) {
    stop();
    const inst = instanceFor();
    const manual = state.manual && inst.name === 'australia' ? { var: 'Q', order: [2, 0, 1] } : null;
    const scene = state.scene ? SCENES.find((s) => s.id === state.scene) : null;
    run = buildRun(inst, { config: currentConfig(), manual: scene ? scene.manual : manual, maxSteps: 4000, preAC3: !!scene?.preAC3 });
    TL = buildTimeline(run);
    fig = buildFigure($('fig'), run, TL, { valueName, onChipInfo: showChip });
    $('slider').max = Math.round(TL.总长);
    p = 0; shownStep = -1; goal = null; lastAsg = null;
    $('chipinfo').textContent = 'Click any domain chip to see who removed it and when it comes back.';
    $('card-t').textContent = scene ? scene.title : 'Free exploration';
    $('card-hint').textContent = scene ? scene.hint : 'Pick a problem and a configuration. Counters are computed exactly as in the Python solver (docs/API.md).';
    $('trunc').hidden = !run.truncated;
    renderParity();
    render(true);
    playing = autoplay; if (playing) runLoop();
  }

  function renderParity() {
    const inst = run.inst, cfg = run.config;
    const id = Object.keys(CONFIGS).find((k) => JSON.stringify(CONFIGS[k]) === JSON.stringify(cfg));
    const box = $('parity');
    if (run.manual) { box.textContent = 'Manual branch: value order changed on purpose, so these counters are not compared with the reference.'; box.className = 'parity muted'; return; }
    if (!inst.python || !id) { box.textContent = 'No Python reference for this combination.'; box.className = 'parity muted'; return; }
    const want = inst.python[id], got = run.stats;
    const keys = ['backtracks', 'assignments', 'constraint_checks', 'values_pruned'];
    const ok = keys.every((k) => want[k] === got[k]);
    box.innerHTML = `Python reference (${id}): ${keys.map((k) => want[k]).join(' / ')} &nbsp;${ok ? '<b class="ok">✓ final counters match</b>' : '<b class="bad">✗ differs</b>'}`;
    box.className = 'parity';
  }

  function showChip(v, val) {
    const i = currentStep();
    $('chipinfo').textContent = fig.chipStory(v, val, i);
  }
  function currentStep() { const h = 呈现(TL, p); return h.过渡 ? h.过渡.事件 : Math.max(0, h.步 - 1); }

  function render(force) {
    const i = fig.画面(p);
    $('slider').value = Math.round(p);
    $('tlabel').textContent = `Step ${i} / ${run.steps.length - 1}`;
    // Current partial assignment: same moment as the picture (assignments flip halfway through their step).
    const hh = 呈现(TL, p), mid = hh.过渡 ? hh.过渡.τ / hh.过渡.时长 : 1;
    const shownSt = mid < 0.5 && i > 0 ? run.steps[i - 1] : run.steps[i];
    const asgKey = JSON.stringify(shownSt.assignment);
    if (asgKey !== lastAsg) {
      lastAsg = asgKey;
      const COLORS = ['#e03131', '#2f9e44', '#1c7ed6', '#f08c00'];
      $('asg').innerHTML = run.variables.map((v) => {
        const x = shownSt.assignment[v];
        if (x === undefined) return `<span class="un">${v} = –</span>`;
        const dot = run.inst.kind === 'queens' ? '' : `<i style="background:${COLORS[x] ?? '#888'}"></i>`;
        return `<span>${dot}${v} = ${valueName(run.inst, x)}</span>`;
      }).join('');
      $('asg').setAttribute('aria-label', `Assigned: ${Object.keys(shownSt.assignment).length} of ${run.variables.length}`);
    }
    const c = run.steps[i].counters;
    for (const [k] of COUNTER_NAMES) $('c-' + k).textContent = c[k];
    const focus = FOCUS[run.steps[i].type] ?? null;
    for (const [k] of COUNTER_NAMES) $('c-' + k).parentNode.classList.toggle('dim', !!focus && !focus.includes(k));
    const n = 已播事件数(TL, p);
    if (n !== shownStep || force) {
      $('now').textContent = n ? TL.事件[n - 1].说明简 : 'Ready.';
      const hist = [];
      for (let j = n - 2; j >= Math.max(0, n - 9); j--) hist.push(`<li><span class="sn">${j}</span> ${TL.事件[j].说明简}</li>`);
      $('hist').innerHTML = hist.join('');
      shownStep = n;
    }
    $('play').textContent = playing ? '❚❚ Pause' : '▶ Play';
  }

  function tick(now) {
    frame = 0;
    const dt = last ? Math.min(now - last, 1000 / 60) : 0; // at most 1/60 s per drawn frame (AE shell rule)
    last = now;
    if (goal !== null) {
      const d = goal - p, st = Math.sign(d) * dt * Math.max(1, state.speed);
      if (Math.abs(st) >= Math.abs(d)) { p = goal; goal = null; } else p += st;
    } else if (playing) {
      p = Math.min(TL.总长, p + dt * state.speed);
      if (p >= TL.总长) playing = false;
    }
    render();
    if ((playing || goal !== null) && !document.hidden) frame = requestAnimationFrame(tick);
  }
  function runLoop() { if (!frame) { last = 0; frame = requestAnimationFrame(tick); } }
  function stop() { if (frame) cancelAnimationFrame(frame); frame = 0; }
  const starts = () => TL.段.filter((s) => s.类 === '过渡').map((s) => s.呈现起);
  const glide = (q) => { playing = false; goal = Math.max(0, Math.min(TL.总长, q)); runLoop(); };

  // Controls
  $('play').onclick = () => { if (!playing && p >= TL.总长) p = 0; playing = !playing; goal = null; render(true); if (playing) runLoop(); else stop(); };
  $('next').onclick = () => glide(starts().find((x) => x > p + 1) ?? TL.总长);
  $('prev').onclick = () => glide([...starts()].reverse().find((x) => x < p - 1) ?? 0);
  $('reset').onclick = () => { playing = false; goal = null; stop(); p = 0; render(true); };
  $('slider').oninput = (e) => { playing = false; goal = null; stop(); p = +e.target.value; render(true); };
  $('speed').oninput = (e) => { state.speed = [0.25, 0.5, 1, 2, 4, 8, 16, 32][+e.target.value]; $('speedv').textContent = state.speed + '×'; };
  document.addEventListener('keydown', (e) => {
    if (['INPUT', 'SELECT'].includes(e.target?.tagName) && e.key !== ' ') return;
    if (e.key === ' ') { e.preventDefault(); $('play').click(); }
    else if (e.key === 'ArrowRight') { e.preventDefault(); $('next').click(); }
    else if (e.key === 'ArrowLeft') { e.preventDefault(); $('prev').click(); }
  });

  // Inputs
  $('preset').innerHTML = PRESETS.map((x) => `<option value="${x.id}">${x.label}</option>`).join('');
  $('config').innerHTML = Object.keys(CONFIGS).map((k) => `<option value="${k}">${CONFIG_TEXT[k]}</option>`).join('') + '<option value="custom">Custom…</option>';
  $('scenes').innerHTML = SCENES.map((s, i) => `<button data-scene="${s.id}"><span class="no">${i + 1}</span> ${s.title}</button>`).join('');
  const syncInputs = () => {
    $('preset').value = state.preset; $('nwrap').hidden = state.preset !== 'queens'; $('n').value = state.n; $('nv').textContent = state.n;
    $('config').value = state.custom ? 'custom' : state.configId;
    $('custom').hidden = !state.custom;
    const c = currentConfig(); $('sel').value = c.select; $('ord').value = c.order; $('inf').value = c.infer;
    $('manualwrap').hidden = state.preset !== 'australia'; $('manual').checked = state.manual;
    document.querySelectorAll('[data-scene]').forEach((b) => b.setAttribute('aria-pressed', String(b.dataset.scene === state.scene)));
  };
  const free = () => { state.scene = null; };
  $('preset').onchange = (e) => { free(); state.preset = e.target.value; if (state.preset !== 'australia') state.manual = false; syncInputs(); rebuild(); };
  $('n').oninput = (e) => { free(); state.n = +e.target.value; syncInputs(); rebuild(); };
  $('config').onchange = (e) => { free(); if (e.target.value === 'custom') state.custom = { ...currentConfig() }; else { state.custom = null; state.configId = e.target.value; } syncInputs(); rebuild(); };
  for (const [id, key] of [['sel', 'select'], ['ord', 'order'], ['inf', 'infer']]) $(id).onchange = (e) => { free(); state.custom = { ...currentConfig(), [key]: e.target.value }; syncInputs(); rebuild(); };
  $('manual').onchange = (e) => { free(); state.manual = e.target.checked; if (state.manual) state.custom = { select: 'static', order: 'static', infer: currentConfig().infer }; syncInputs(); rebuild(); };
  document.querySelectorAll('[data-scene]').forEach((b) => b.onclick = () => {
    const s = SCENES.find((x) => x.id === b.dataset.scene);
    state.scene = s.id; state.preset = s.preset; state.n = s.n ?? state.n; state.custom = { ...s.config }; state.manual = !!s.manual;
    syncInputs(); rebuild();
  });

  // Test hooks (same names as AE's shell, so AE's browser checks can drive this page).
  window.__seek = (q) => { playing = false; goal = null; stop(); p = Math.max(0, Math.min(TL.总长, q)); render(true); return p; };
  window.__play = (q, sp) => { goal = null; if (q !== undefined) p = q; if (sp) state.speed = sp; playing = true; render(true); runLoop(); };
  window.__state = () => ({ p, playing, speed: state.speed, step: currentStep(), scene: state.scene });
  Object.defineProperty(window, '__TL', { get: () => TL });
  window.__run = () => ({ stats: run.stats, steps: run.steps.length, config: run.config, manual: run.manual, instance: run.inst.name });
  window.__scene = (id) => document.querySelector(`[data-scene="${id}"]`).click();

  const want = (location.hash.match(/scene=([\w-]+)/) || [])[1];
  const s0 = SCENES.find((x) => x.id === want) ?? SCENES[0];
  state.scene = s0.id; state.preset = s0.preset; state.n = s0.n ?? state.n; state.custom = { ...s0.config }; state.manual = !!s0.manual;
  syncInputs(); rebuild({ autoplay: false });
})();
