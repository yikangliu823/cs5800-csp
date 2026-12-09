// Figure: constraint graph (or N-Queens board) with per-value domain chips, plus an undo stack.
// Plain script (no imports): build.mjs inlines it. Needs 呈现(TL, p) from AE's timeline-rt.mjs.
// The picture is a pure function of the presentation time p (AE principle P7):
// before-state = snapshot of the previous step, after-state = this step, τ = progress.

const VALUE_COLORS = ['#e03131', '#2f9e44', '#1c7ed6', '#f08c00'];
const GRAY = '#cfcfc9', INK = '#1b1b1d', MUTED = '#6b6a64', HOT = '#e03131', PAPER = '#fbfbfa';
const SVGNS = 'http://www.w3.org/2000/svg';
const AUS_POS = { WA: [92, 200], NT: [222, 92], SA: [238, 250], Q: [370, 120], NSW: [392, 280], V: [318, 392], T: [404, 470] };

function el(tag, attrs = {}, parent = null) {
  const n = document.createElementNS(SVGNS, tag);
  for (const [k, v] of Object.entries(attrs)) n.setAttribute(k, v);
  if (parent) parent.appendChild(n);
  return n;
}
const ease = (x) => 0.5 - 0.5 * Math.cos(Math.PI * Math.max(0, Math.min(1, x)));
const win = (t, a, b) => ease((t - a) / (b - a));
function mix(a, b, t) {
  const h = (c) => [1, 3, 5].map((i) => parseInt(c.slice(i, i + 2), 16));
  const x = h(a), y = h(b);
  return 'rgb(' + x.map((v, i) => Math.round(v + (y[i] - v) * t)).join(',') + ')';
}
function circleLayout(vars, cx, cy, r) {
  const out = {};
  vars.forEach((v, i) => { const a = -Math.PI / 2 + (2 * Math.PI * i) / vars.length; out[v] = [cx + r * Math.cos(a), cy + r * Math.sin(a)]; });
  return out;
}

// run: buildRun() result; TL: buildTimeline(run); host: DOM element to fill.
// Returns { 画面(p), info(step) } and wires chip clicks to onChipInfo.
function buildFigure(host, run, TL, { valueName, onChipInfo = () => {} } = {}) {
  host.replaceChildren();
  const { inst, steps, variables, neighbors } = run;
  const queens = inst.kind === 'queens';
  const domains = inst.model.domains;
  const W = queens ? 520 : 500, H = queens ? 540 : 520;
  const svg = el('svg', { viewBox: `0 0 ${W} ${H}`, role: 'img', 'aria-label': 'Constraint graph with domain chips', class: 'csp-svg' }, host);
  const vn = (v) => valueName(inst, v);
  const chips = {}; // var -> value -> { rect, tag, cx, cy }
  const nodes = {}; // var -> { circle, label, ring, x, y }
  const edges = {}; // "a|b" -> line
  const ekey = (a, b) => (a < b ? `${a}|${b}` : `${b}|${a}`);
  const causeLine = el('line', { class: 'cause', stroke: HOT, 'stroke-width': 2.2, 'stroke-dasharray': '5 4', opacity: 0 }, null);

  if (!queens) {
    const pos = inst.name === 'australia' ? AUS_POS : circleLayout(variables, W / 2, H / 2 - 10, Math.min(W, H) / 2 - 90);
    const gEdges = el('g', {}, svg);
    for (const a of variables) for (const b of neighbors[a]) {
      if (a < b || !edges[ekey(a, b)]) {
        const k = ekey(a, b);
        if (edges[k]) continue;
        edges[k] = el('line', { x1: pos[a][0], y1: pos[a][1], x2: pos[b][0], y2: pos[b][1], stroke: '#b9b7ae', 'stroke-width': 2 }, gEdges);
      }
    }
    svg.appendChild(causeLine);
    const gNodes = el('g', {}, svg);
    for (const v of variables) {
      const [x, y] = pos[v];
      const ring = el('circle', { cx: x, cy: y, r: 31, fill: 'none', stroke: INK, 'stroke-width': 3, opacity: 0, 'data-node': v }, gNodes);
      const circle = el('circle', { cx: x, cy: y, r: 24, fill: PAPER, stroke: INK, 'stroke-width': 2, 'data-bead': '', 'data-id': `node-${v}`, 'data-d': 48 }, gNodes);
      const label = el('text', { x, y: y + 5, 'text-anchor': 'middle', 'font-size': v.length > 2 ? 12 : 14, 'font-weight': 700, fill: INK }, gNodes);
      label.textContent = v;
      nodes[v] = { circle, label, ring, x, y };
      const vals = domains[v], cw = 22, gap = 4, total = vals.length * cw + (vals.length - 1) * gap;
      chips[v] = {};
      vals.forEach((val, i) => {
        const cx = x - total / 2 + i * (cw + gap), cy = y + 32;
        const g = el('g', { class: 'chip', 'data-var': v, 'data-val': val, tabindex: 0, role: 'button', 'aria-label': `${v}: ${vn(val)}` }, gNodes);
        const rect = el('rect', { 'data-bead': '', 'data-id': `chip-${v}-${val}`, 'data-d': 22, x: cx, y: cy, width: cw, height: 15, rx: 3, fill: VALUE_COLORS[val] ?? '#888', stroke: '#ffffff', 'stroke-width': 1 }, g);
        const strike = el('line', { x1: cx + 3, y1: cy + 12, x2: cx + cw - 3, y2: cy + 3, stroke: '#7a7973', 'stroke-width': 1.6, opacity: 0 }, g);
        const tag = el('text', { x: cx + cw / 2, y: cy + 26, 'text-anchor': 'middle', 'font-size': 11, 'font-weight': 600, fill: MUTED, opacity: 0 }, g);
        chips[v][val] = { rect, strike, tag, g, x: cx + cw / 2, y: cy + 7, color: VALUE_COLORS[val] ?? '#888' };
        g.addEventListener('click', () => onChipInfo(v, val));
        g.addEventListener('keydown', (e) => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); onChipInfo(v, val); } });
      });
    }
  } else {
    // N-Queens: column c = variable Qc, row r = value r. The board IS the domain table.
    const n = variables.length, cell = Math.min(52, Math.floor((W - 60) / n)), ox = (W - n * cell) / 2, oy = 54;
    svg.appendChild(causeLine);
    for (let r = 0; r < n; r++) { const t = el('text', { x: ox - 8, y: oy + r * cell + cell / 2 + 4, 'text-anchor': 'end', 'font-size': 12, fill: MUTED }, svg); t.textContent = `row ${r + 1}`; }
    variables.forEach((v, c) => {
      const lx = ox + c * cell + cell / 2;
      const label = el('text', { x: lx, y: oy - 8, 'text-anchor': 'middle', 'font-size': 12, 'font-weight': 700, fill: INK }, svg);
      label.textContent = v;
      const ring = el('rect', { x: ox + c * cell - 2, y: oy - 2, width: cell + 4, height: n * cell + 4, fill: 'none', stroke: INK, 'stroke-width': 3, opacity: 0, rx: 4, 'data-node': v }, svg);
      const circle = el('rect', { x: ox + c * cell, y: oy, width: cell, height: n * cell, fill: 'none', stroke: 'none' }, svg);
      nodes[v] = { circle, label, ring, x: lx, y: oy + (n * cell) / 2 };
      chips[v] = {};
      domains[v].forEach((r) => {
        const x = ox + c * cell, y = oy + r * cell;
        const g = el('g', { class: 'chip', 'data-var': v, 'data-val': r, tabindex: 0, role: 'button', 'aria-label': `${v}: ${vn(r)}` }, svg);
        const base = (r + c) % 2 ? '#e9e6dc' : '#f7f5ee';
        const rect = el('rect', { 'data-bead': '', 'data-id': `chip-${v}-${r}`, 'data-d': cell - 2, x: x + 1, y: y + 1, width: cell - 2, height: cell - 2, rx: 3, fill: base }, g);
        const strike = el('line', { x1: x + 8, y1: y + cell - 8, x2: x + cell - 8, y2: y + 8, stroke: '#7a7973', 'stroke-width': 1.6, opacity: 0 }, g);
        const tag = el('text', { x: x + cell / 2, y: y + cell - 6, 'text-anchor': 'middle', 'font-size': 9, fill: MUTED, opacity: 0 }, g);
        const queen = el('text', { x: x + cell / 2, y: y + cell / 2 + 9, 'text-anchor': 'middle', 'font-size': Math.round(cell * 0.55), fill: INK, opacity: 0 }, g);
        queen.textContent = '♛';
        chips[v][r] = { rect, strike, tag, g, queen, x: x + cell / 2, y: y + cell / 2, color: base, live: '#ffffff' };
        g.addEventListener('click', () => onChipInfo(v, r));
        g.addEventListener('keydown', (e) => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); onChipInfo(v, r); } });
      });
    });
  }

  svg.appendChild(causeLine); // on top of chips and nodes

  // Heuristic overlays: a badge per variable (MRV: legal values left · degree: unassigned neighbors)
  // and a score per value (LCV: options it would take from neighbors). Hidden unless a choice is being explained.
  const BLUE = '#1971c2';
  const gHeur = el('g', { class: 'heur', 'pointer-events': 'none' }, svg);
  const badges = {};
  const cellW = queens ? Math.min(52, Math.floor((W - 60) / variables.length)) : 0;
  const leftLabel = queens ? el('text', { x: (W - variables.length * cellW) / 2 - 6, y: 54 - 30 + 3.5, 'text-anchor': 'end', 'font-size': 11, fill: MUTED, opacity: 0 }, gHeur) : null;
  if (leftLabel) leftLabel.textContent = 'left:';
  for (const v of variables) {
    const n = nodes[v];
    const bx = n.x, by = queens ? 54 - 30 : n.y - 44;
    const g = el('g', { opacity: 0, 'data-badge': v }, gHeur);
    const bw = queens ? Math.min(40, cellW - 6) : 92;
    const bg = el('rect', { x: bx - bw / 2, y: by - 10, width: bw, height: 18, rx: 9, fill: '#ffffff', stroke: '#b9b7ae', 'stroke-width': 1 }, g);
    const tx = el('text', { x: bx, y: by + 3.5, 'text-anchor': 'middle', 'font-size': 11, fill: MUTED }, g);
    badges[v] = { g, bg, tx };
  }
  const scores = {};
  for (const v of variables) {
    scores[v] = {};
    for (const val of domains[v]) {
      const c = chips[v][val];
      const tx = el('text', { x: c.x, y: c.y + 4, 'text-anchor': 'middle', 'font-size': queens ? 14 : 11, 'font-weight': 700, fill: queens ? INK : '#ffffff', stroke: queens ? 'none' : 'rgba(0,0,0,.35)', 'stroke-width': 0.6, opacity: 0 }, gHeur);
      scores[v][val] = tx;
    }
  }
  // Rule lines: top-left on the graph; below the board on N-Queens (the board's top holds the badges).
  const boardBottom = queens ? 54 + variables.length * cellW : 0;
  const rule = el('text', { x: 8, y: queens ? boardBottom + 22 : 16, 'font-size': 12, fill: INK, opacity: 0 }, gHeur);
  const rule2 = el('text', { x: 8, y: queens ? boardBottom + 38 : 31, 'font-size': 12, fill: INK, opacity: 0 }, gHeur);
  const first = el('text', { 'text-anchor': 'middle', 'font-size': 11, 'font-weight': 700, fill: BLUE, opacity: 0 }, gHeur);
  first.textContent = '1st';
  const ruleText = (kind) => kind === 'lcv'
    ? (queens ? ['Number = squares this row would take from the other columns.', 'Fewest is tried first; a tie goes to the top row.'] : ['Number = options this value would take from the neighbors.', 'Fewest is tried first; a tie keeps red, green, blue order.'])
    : queens ? ['Number = rows still possible in each column.', 'Fewest wins; a tie goes to the leftmost column.']
      : run.config.select === 'mrv+degree' ? ['left = legal values · nbr = unassigned neighbors.', 'Fewest left wins; tie → most nbr; tie → listed order.']
        : ['left = legal values. Fewest left wins;', 'a tie goes to the listed order.'];
  const setRule = (kind, op) => {
    const [a, b] = ruleText(kind);
    rule.textContent = a; rule2.textContent = b; rule.setAttribute('opacity', op); rule2.setAttribute('opacity', op);
  };
  function drawHeuristics(s, before, t) {
    rule.setAttribute('opacity', 0); rule2.setAttribute('opacity', 0); first.setAttribute('opacity', 0);
    for (const v of variables) badges[v].g.setAttribute('opacity', 0);
    if (leftLabel) leftLabel.setAttribute('opacity', 0);
    for (const v of variables) for (const val of domains[v]) scores[v][val].setAttribute('opacity', 0);
    // Which explanation is on screen, and how visible.
    let sel = null, selOp = 0, lcv = null, lcvOp = 0;
    if (s.type === 'select') { sel = s; selOp = win(t, 0, 0.25); }
    else if (s.type === 'lcv') { sel = s.choice; selOp = 1 - 0.6 * win(t, 0.5, 1); lcv = s; lcvOp = win(t, 0, 0.25); }
    else if (before && before.type === 'select') { sel = before; selOp = 1 - win(t, 0, 0.35); }
    else if (before && before.type === 'lcv') { sel = before.choice; selOp = 0.4 * (1 - win(t, 0, 0.35)); lcv = before; lcvOp = 1 - win(t, 0, 0.35); }
    if (sel && selOp > 0) {
      const r = sel.reason, deg = run.config.select === 'mrv+degree' && !queens;
      for (const [v, z] of Object.entries(sel.sizes)) {
        const b = badges[v], inFew = r.fewest.includes(v), win1 = v === sel.var;
        b.tx.textContent = queens ? `${z.size}` : deg ? `${z.size} left · ${z.degree} nbr` : `${z.size} left`;
        b.tx.setAttribute('fill', win1 ? '#ffffff' : inFew ? INK : MUTED);
        b.tx.setAttribute('font-weight', inFew ? 700 : 400);
        b.bg.setAttribute('fill', win1 ? BLUE : '#ffffff');
        b.g.setAttribute('data-win', win1 ? '1' : '0');
        b.bg.setAttribute('stroke', win1 ? BLUE : inFew ? INK : '#b9b7ae');
        b.g.setAttribute('opacity', selOp);
      }
      if (leftLabel) leftLabel.setAttribute('opacity', selOp);
      if (!lcv || lcvOp <= 0) setRule('select', selOp);
      if (s.type === 'select' || s.type === 'lcv') { const n = nodes[sel.var]; n.ring.setAttribute('opacity', s.type === 'select' ? win(t, 0.45, 0.8) : 1); n.ring.setAttribute('stroke', BLUE); }
    }
    if (lcv && lcvOp > 0) {
      const best = Math.min(...lcv.values.map((x) => lcv.scores[x]));
      for (const val of lcv.values) {
        const tx = scores[lcv.var][val];
        tx.textContent = lcv.scores[val];
        tx.setAttribute('data-score', `${lcv.var}:${val}`);
        const top = lcv.scores[val] === best;
        tx.setAttribute('fill', queens ? (top ? BLUE : MUTED) : '#ffffff');
        tx.setAttribute('font-size', (queens ? 14 : 11) + (top ? 3 : 0));
        tx.setAttribute('opacity', lcvOp);
      }
      const c0 = chips[lcv.var][lcv.values[0]];
      first.setAttribute('x', queens ? c0.x + cellW / 2 - 12 : c0.x); first.setAttribute('y', queens ? c0.y - cellW / 2 + 13 : c0.y + 20);
      first.setAttribute('opacity', lcvOp);
      setRule('lcv', lcvOp);
    }
  }

  // Undo stack (HTML, beside the SVG).
  const stackBox = document.createElement('div');
  stackBox.className = 'stack';
  stackBox.innerHTML = '<h3>Undo stack <span class="muted">(newest on top)</span></h3><ol></ol><p class="muted stack-empty"></p>';
  host.appendChild(stackBox);
  const stackList = stackBox.querySelector('ol'), stackEmpty = stackBox.querySelector('.stack-empty');
  let stackShown = null;

  function chipColor(v, val, st, assignment) {
    const c = chips[v][val];
    if (st) return GRAY;
    if (queens) return c.color;
    return c.color;
  }
  function drawChip(v, val, before, after, t, assignmentAfter, focusVar) {
    const c = chips[v][val], b = before.status[v][val], a = after.status[v][val];
    const k = b && !a ? 1 - t : !b && a ? t : a ? 1 : 0; // 1 = fully pruned
    c.rect.setAttribute('fill', mix(c.color, GRAY, k));
    c.strike.setAttribute('opacity', k);
    const who = a || b;
    c.tag.textContent = who ? who.by : '';
    c.tag.setAttribute('opacity', k);
    // Singleton restriction while assigned: other values are set aside (outline), not pruned.
    const asideOf = (st) => { const x = st.assignment[v]; return x !== undefined && x !== val && !st.status[v][val] ? 1 : 0; };
    const ak = asideOf(before) + (asideOf(after) - asideOf(before)) * t; // 1 = set aside, blended like every other change
    // Set aside (variable assigned to another value): hollow dashed outline, clearly unlike a gray pruned chip.
    if (!queens) {
      if (ak > 0 && k === 0) { c.rect.setAttribute('fill', mix(c.color, '#ffffff', ak)); c.rect.setAttribute('stroke', mix('#ffffff', c.color, ak)); }
      else c.rect.setAttribute('stroke', '#ffffff');
      c.rect.setAttribute('stroke-width', 1 + ak);
      c.rect.setAttribute('stroke-dasharray', ak > 0.5 ? '3 2' : 'none');
      c.rect.setAttribute('fill-opacity', 1);
    } else c.rect.setAttribute('fill-opacity', 1 - 0.55 * ak);
    if (queens) c.queen.setAttribute('opacity', (t < 0.5 ? before : after).assignment[v] === val ? 1 : 0);
  }

  const firstAssign = steps.findIndex((x) => x.type === 'assign');
  let everAssigned = false;
  function renderStack(st, hiVar, hiVal, mode) {
    const key = JSON.stringify(st.stack) + hiVar + hiVal + mode + everAssigned;
    if (key === stackShown) return;
    stackShown = key;
    stackEmpty.hidden = st.stack.length > 0;
    stackEmpty.textContent = !everAssigned ? 'Empty: nothing assigned yet.' : 'Empty: every assignment has been undone.';
    stackList.replaceChildren(...st.stack.slice().reverse().map((f, i) => {
      const li = document.createElement('li');
      if (i === 0) li.className = 'top';
      const items = f.removed.map((r) => {
        const hot = r.var === hiVar && r.value === hiVal;
        return `<span class="rm${r.restored ? ' back' : ''}${hot ? ' hot' : ''}">${r.var}:${vn(r.value)}</span>`;
      }).join(' ');
      li.innerHTML = `<b>${f.var} = ${vn(f.value)}</b>${f.removed.length ? ' removed ' + items : ' <span class="muted">removed nothing</span>'}`;
      return li;
    }));
  }

  function 画面(p) {
    const h = 呈现(TL, p);
    let i, t;
    if (h.过渡) { i = h.过渡.事件; t = h.过渡.τ / h.过渡.时长; } else { i = Math.max(0, h.步 - 1); t = 1; }
    const after = steps[i], before = steps[Math.max(0, i - 1)] ?? after, s = after;
    const tt = i === 0 ? 1 : t;
    for (const v of variables) for (const val of domains[v]) drawChip(v, val, before, after, tt, after.assignment);
    // Nodes: fill = assigned value color.
    for (const v of variables) {
      const n = nodes[v], ba = before.assignment[v], aa = after.assignment[v];
      if (!queens) {
        const from = ba === undefined ? PAPER : VALUE_COLORS[ba], to = aa === undefined ? PAPER : VALUE_COLORS[aa];
        n.circle.setAttribute('fill', from === to ? to : mix(from, to, tt));
        n.label.setAttribute('fill', (tt < 0.5 ? ba : aa) === undefined ? INK : '#ffffff');
        n.circle.setAttribute('stroke', INK); n.circle.setAttribute('stroke-width', 2);
      }
      n.ring.setAttribute('opacity', 0);
      n.ring.setAttribute('stroke', INK);
      n.ring.setAttribute('stroke-dasharray', 'none');
    }
    for (const k in edges) { edges[k].setAttribute('stroke', '#b9b7ae'); edges[k].setAttribute('stroke-width', 2); }
    causeLine.setAttribute('opacity', 0);
    let hiVar = null, hiVal = null;
    const pulse = (x) => Math.max(0, Math.sin(Math.PI * x * 3)); // three flashes over the transition
    switch (s.type) {
      case 'assign': nodes[s.var].ring.setAttribute('opacity', 1); break;
      case 'reject': {
        const n = nodes[s.var]; n.ring.setAttribute('opacity', 1); n.ring.setAttribute('stroke', HOT);
        if (!queens && s.culprit) { const e = edges[ekey(s.var, s.culprit)]; e.setAttribute('stroke', HOT); e.setAttribute('stroke-width', 2 + 3 * (1 - Math.abs(2 * t - 1))); }
        if (queens && s.culprit) { const a = chips[s.var][s.value], b = chips[s.culprit][after.assignment[s.culprit]]; causeLine.setAttribute('x1', a.x); causeLine.setAttribute('y1', a.y); causeLine.setAttribute('x2', b.x); causeLine.setAttribute('y2', b.y); causeLine.setAttribute('opacity', 1 - Math.abs(2 * t - 1)); }
        break;
      }
      case 'prune': {
        const from = nodes[s.cause.assigned], c = chips[s.var][s.value];
        const fx = queens ? chips[s.cause.assigned][s.cause.value].x : from.x, fy = queens ? chips[s.cause.assigned][s.cause.value].y : from.y;
        causeLine.setAttribute('x1', fx); causeLine.setAttribute('y1', fy); causeLine.setAttribute('x2', c.x); causeLine.setAttribute('y2', c.y);
        causeLine.setAttribute('opacity', Math.min(1, 3 * t) * (1 - win(t, 0.75, 1)));
        hiVar = s.var; hiVal = s.value;
        break;
      }
      case 'wipeout': {
        const n = nodes[s.var], k = pulse(t);
        if (!queens) { n.circle.setAttribute('stroke', mix(INK, HOT, k)); n.circle.setAttribute('stroke-width', 2 + 4 * k); n.circle.setAttribute('fill', mix(PAPER, '#ffc9c9', k)); }
        n.ring.setAttribute('opacity', k); n.ring.setAttribute('stroke', HOT);
        break;
      }
      case 'restore': {
        hiVar = s.var; hiVal = s.value;
        const n = nodes[s.cause.assigned]; // the assignment being undone
        n.ring.setAttribute('opacity', 1); n.ring.setAttribute('stroke', '#adb5bd');
        break;
      }
      case 'unassign': nodes[s.var].ring.setAttribute('opacity', 1 - t); break;
      case 'backtrack': { const n = nodes[s.var]; n.ring.setAttribute('opacity', 1 - Math.abs(2 * t - 1)); n.ring.setAttribute('stroke', '#868e96'); break; }
      case 'ac3': for (const v of variables) { nodes[v].ring.setAttribute('opacity', 0.5 * (1 - Math.abs(2 * t - 1))); nodes[v].ring.setAttribute('stroke', '#1971c2'); } for (const k in edges) edges[k].setAttribute('stroke', mix('#b9b7ae', '#1971c2', 1 - Math.abs(2 * t - 1))); break;
      case 'solution': for (const v of variables) { nodes[v].ring.setAttribute('opacity', tt); nodes[v].ring.setAttribute('stroke', '#2f9e44'); } break;
      default: break;
    }
    everAssigned = firstAssign >= 0 && (i > firstAssign || (i === firstAssign && tt >= 0.5));
    drawHeuristics(s, i > 0 ? before : null, tt);
    renderStack(tt < 0.5 && (s.type === 'assign' || s.type === 'unassign') ? before : after, hiVar, hiVal, s.type);
    return i;
  }

  // Provenance of a chip at step i: when it was removed and when it comes back.
  function chipStory(v, val, i) {
    const st = steps[i].status[v][val];
    if (!st) {
      const next = steps.findIndex((x, k) => k > i && x.type === 'prune' && x.var === v && x.value === val);
      return `${v}: ${vn(val)} is still possible at step ${i}.` + (next > 0 ? ` It will be removed at step ${next} by ${steps[next].cause.assigned} = ${vn(steps[next].cause.value)}.` : ' It is never removed later in this run.');
    }
    const back = steps.findIndex((x, k) => k > i && x.type === 'restore' && x.var === v && x.value === val);
    const how = st.arc ? `arc consistency on ${st.arc[0]} → ${st.arc[1]}` : 'forward checking';
    return `${v}: ${vn(val)} was removed at step ${st.step} by ${st.by} = ${vn(st.byValue)} (${how}).` + (back > 0 ? ` It comes back at step ${back}, when ${st.by} = ${vn(st.byValue)} is undone.` : ' It is not put back before the run ends.');
  }
  return { 画面, chipStory };
}
