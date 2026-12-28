'use strict';
/* Draws flowcharts and system diagrams. The app decides where boxes go, never the model. */
const NODE_HEIGHT = 50;

/* Which step each box is, counted from the start, and which arrows lead back. */
function layers(b) {
  const out = {}, back = new Set(), level = {}, seen = {};
  b.nodes.forEach(n => { out[n.id] = b.edges.filter(e => e.source === n.id); level[n.id] = 0; });
  const walk = id => {
    seen[id] = 1;
    out[id].forEach(e => { if (seen[e.target] === 1) back.add(e); else if (!seen[e.target]) walk(e.target); });
    seen[id] = 2;
  };
  const isTarget = new Set(b.edges.map(e => e.target));
  [...b.nodes].sort((x, y) => isTarget.has(x.id) - isTarget.has(y.id)).forEach(n => { if (!seen[n.id]) walk(n.id); });
  b.nodes.forEach(() => b.edges.forEach(e => { if (!back.has(e)) level[e.target] = Math.max(level[e.target], level[e.source] + 1); }));
  return {level, back};
}

/* The middle of every box, for the room there is: from left to right, else from top to bottom. */
function places(b, room) {
  const {level, back} = layers(b), columns = [], via = new Map();
  b.nodes.forEach(n => (columns[level[n.id]] ??= []).push(n));
  /* An arrow over several columns gets a place of its own in each, so it never runs behind a box. */
  const links = [];
  b.edges.forEach((e, i) => {
    if (back.has(e)) return;
    let from = e.source;
    for (let l = level[e.source] + 1; l < level[e.target]; l++) {
      const id = `via ${i} ${l}`;
      columns[l].push({id});
      via.set(e, [...via.get(e) ?? [], id]);
      links.push([from, id, l - 1]);
      from = id;
    }
    links.push([from, e.target, level[e.target] - 1]);
  });
  const gap = Math.max(34, ...b.edges.filter(e => !back.has(e)).map(e => e.label.length * 7.6 + 20));
  const isTall = columns.length * 100 + (columns.length - 1) * gap > room;
  const width = isTall ? 136 : Math.max(100, Math.min(150, (room - (columns.length - 1) * gap) / columns.length));
  columns.forEach((column, i) => {
    if (!i) return;
    const rank = n => {
      const before = links.filter(l => l[1] === n.id).map(([from, , at]) => (columns[at].findIndex(m => m.id === from) + .5) / columns[at].length);
      return before.length ? before.reduce((a, v) => a + v, 0) / before.length : .5;
    };
    column.sort((m, n) => rank(m) - rank(n));
  });
  const most = Math.max(...columns.map(c => c.length)), at = {};
  let w, h;
  if (isTall) {
    const side = back.size ? 34 : 0;
    w = Math.max(room, most * (width + 44) + side);
    h = columns.length * 90;
    columns.forEach((c, i) => c.forEach((n, j) => { at[n.id] = [(w - side) / 2 + (j - (c.length - 1) / 2) * (width + 44), i * 90 + NODE_HEIGHT / 2 + 2]; }));
  } else {
    const step = Math.min(width + 90, Math.max(width + gap, (room - width - 2) / Math.max(1, columns.length - 1)));
    w = Math.max(room, step * (columns.length - 1) + width + 2);
    h = most * 78 + (back.size ? 26 : 2);
    columns.forEach((c, i) => c.forEach((n, j) => { at[n.id] = [i * step + width / 2 + 1, most * 39 + (j - (c.length - 1) / 2) * 78]; }));
  }
  const within = (v, half, size) => Math.min(size - half - 2, Math.max(half + 2, v));
  b.nodes.forEach(n => {
    if (n.moved_x || n.moved_y) at[n.id] = [within(at[n.id][0] + n.moved_x, width / 2, w), within(at[n.id][1] + n.moved_y, NODE_HEIGHT / 2, h)];
  });
  return {at, level, back, via, width, w, h, isTall};
}

/* One arrow, with its head and label. */
function arrow(e, p) {
  const [ax, ay] = p.at[e.source], [bx, by] = p.at[e.target], half = p.width / 2, low = NODE_HEIGHT / 2;
  let d, u, v, x, y, lx, ly;  // (u, v) is the direction in which it arrives at (x, y)
  if (p.back.has(e) && p.isTall) {
    const r = Math.max(ax, bx) + half + 24;
    [x, y, u, v, lx, ly] = [bx + half, by, -1, 0, r, (ay + by) / 2];
    d = `M${ax + half} ${ay}C${r + 8} ${ay} ${r + 8} ${by} ${x} ${y}`;
  } else if (p.back.has(e)) {
    const q = Math.max(ay, by) + low + 28;
    [x, y, u, v, lx, ly] = [bx, by + low, 0, -1, (ax + bx) / 2, q];
    d = `M${ax} ${ay + low}C${ax} ${q} ${bx} ${q} ${x} ${y}`;
  } else if (p.isTall) {
    [x, y, u, v] = [bx, by - low, 0, 1];
    d = `M${ax} ${ay + low}`;
    let [px, py] = [ax, ay + low];
    for (const [qx, qy, end] of [...(p.via.get(e) ?? []).map(id => [p.at[id][0], p.at[id][1] - low, p.at[id][1] + low]), [x, y, y]]) {
      const m = (py + qy) / 2;
      if (lx === undefined) [lx, ly] = [px === qx ? px + 30 : px + (qx - px) * .72, m + 5];
      d += `C${px} ${m} ${qx} ${m} ${qx} ${qy}L${qx} ${end}`;
      [px, py] = [qx, end];
    }
  } else {
    [x, y, u, v] = [bx - half, by, 1, 0];
    d = `M${ax + half} ${ay}`;
    let [px, py] = [ax + half, ay];
    for (const [qx, qy, end] of [...(p.via.get(e) ?? []).map(id => [p.at[id][0] - half, p.at[id][1], p.at[id][0] + half]), [x, y, x]]) {
      const m = (px + qx) / 2;
      if (lx === undefined) [lx, ly] = [m, (py + qy) / 2 - (py === qy ? 8 : -5)];
      d += `C${m} ${py} ${m} ${qy} ${qx} ${qy}L${end} ${qy}`;
      [px, py] = [end, qy];
    }
  }
  const i = Math.max(1, p.level[e.target] * 2 - 1);
  const head = `M${x - u * 7 - v * 4.5} ${y - v * 7 - u * 4.5}L${x} ${y}L${x - u * 7 + v * 4.5} ${y - v * 7 + u * 4.5}`;
  return `<path class="e" style="--i:${i}" d="${d}${head}"/>${e.label ? `<text class="l" style="--i:${i}" x="${lx}" y="${ly}">${esc(e.label)}</text>` : ''}`;
}

/* One box. Its shape says what it is: a decision, a database, a queue. */
function box(n, p, isNew, isChosen) {
  const [x, y] = p.at[n.id], w = p.width, h = NODE_HEIGHT, l = x - w / 2, t = y - h / 2, lines = [];
  for (const word of n.label.split(/\s+/)) {
    if (lines.length && `${lines.at(-1)} ${word}`.length <= w / 8.6) lines[lines.length - 1] += ` ${word}`;
    else lines.push(word);
  }
  if (lines.length > 2) lines.splice(1, lines.length, `${lines.slice(1).join(' ').slice(0, 12)}…`);
  const round = ['start', 'end', 'user'].includes(n.kind) ? h / 2 : 5;
  const shape = n.kind === 'decision' ? `<path class="s" d="M${l} ${y}L${l + 14} ${t}H${l + w - 14}L${l + w} ${y}L${l + w - 14} ${t + h}H${l + 14}z"/>`
    : n.kind === 'database' ? `<path class="s" d="M${l} ${t + 7}C${l} ${t - 3} ${l + w} ${t - 3} ${l + w} ${t + 7}V${t + h - 7}C${l + w} ${t + h + 3} ${l} ${t + h + 3} ${l} ${t + h - 7}z"/><path class="e" d="M${l} ${t + 7}C${l} ${t + 17} ${l + w} ${t + 17} ${l + w} ${t + 7}"/>`
    : `<rect class="s" x="${l}" y="${t}" width="${w}" height="${h}" rx="${round}"/>${n.kind === 'queue' ? `<path class="e" d="M${l + w - 8} ${t}v${h}M${l + w - 16} ${t}v${h}"/>` : ''}`;
  const tx = x - (n.kind === 'queue' ? 8 : 0), ty = y + 5 + (n.kind === 'database' ? 4 : 0) - (lines.length - 1) * 8.5;
  return `<g class="node ${esc(n.kind)} ${isNew ? 'new' : ''} ${isChosen ? 'on' : ''}" style="--i:${p.level[n.id] * 2}" data-node="${esc(n.id)}"><title>${esc(n.label)}</title>${shape}<text>${lines.map((q, j) => `<tspan x="${tx}" y="${ty + j * 17}">${esc(q)}</tspan>`).join('')}</text></g>`;
}

function drawDiagram(b, el, newNodes, chosen) {
  const p = places(b, el.clientWidth - 2);
  el.innerHTML = `<svg class="dia" width="${p.w}" height="${p.h}" role="img" aria-label="${esc(b.title)}: ${esc(b.nodes.map(n => n.label).join(', '))}">${b.edges.map(e => arrow(e, p)).join('')}${b.nodes.map(n => box(n, p, newNodes.has(n.id), chosen === n.id)).join('')}</svg>`;
}

/* A chart with a line. Bars are plain HTML, in page.js. */
function drawCurve(b, el) {
  const w = Math.max(300, el.clientWidth - 2), h = 240, left = 50, right = w - 50, values = b.points.map(p => p.value);
  const top = Math.max(...values, 0), low = Math.min(...values, 0), span = top - low || 1;
  const x = i => b.points.length > 1 ? left + i * (right - left) / (b.points.length - 1) : w / 2;
  const y = v => 34 + (1 - (v - low) / span) * (h - 80);
  el.innerHTML = `<svg class="dia" width="${w}" height="${h}" role="img" aria-label="${esc(b.title)}"><path class="curve" d="M${b.points.map((p, i) => `${x(i)} ${y(p.value)}`).join('L')}"/>${b.points.map((p, i) => `<circle class="dot ${p.is_marked ? 'new' : ''}" cx="${x(i)}" cy="${y(p.value)}" r="${p.is_marked ? 7 : 4}"/><text x="${x(i)}" y="${y(p.value) - 14}">${esc(amount(p.value))}</text><text class="l" x="${x(i)}" y="${h - 8}">${esc(p.label)}</text>`).join('')}</svg>`;
}
