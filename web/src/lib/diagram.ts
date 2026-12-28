import type { BlockJson, DiagramEdge, DiagramNode } from "../vite-env.d";
import { amount, esc } from "./utils";

const NODE_HEIGHT = 50;

type PlaceResult = {
  at: Record<string, [number, number]>;
  level: Record<string, number>;
  back: Set<DiagramEdge>;
  via: Map<DiagramEdge, string[]>;
  width: number;
  w: number;
  h: number;
  isTall: boolean;
};

function layers(b: BlockJson) {
  const nodes = b.nodes ?? [];
  const edges = b.edges ?? [];
  const out: Record<string, DiagramEdge[]> = {};
  const back = new Set<DiagramEdge>();
  const level: Record<string, number> = {};
  const seen: Record<string, number> = {};
  nodes.forEach((n) => {
    out[n.id] = edges.filter((e) => e.source === n.id);
    level[n.id] = 0;
  });
  const walk = (id: string) => {
    seen[id] = 1;
    out[id].forEach((e) => {
      if (seen[e.target] === 1) back.add(e);
      else if (!seen[e.target]) walk(e.target);
    });
    seen[id] = 2;
  };
  const isTarget = new Set(edges.map((e) => e.target));
  [...nodes]
    .sort((x, y) => Number(isTarget.has(x.id)) - Number(isTarget.has(y.id)))
    .forEach((n) => {
      if (!seen[n.id]) walk(n.id);
    });
  nodes.forEach(() =>
    edges.forEach((e) => {
      if (!back.has(e))
        level[e.target] = Math.max(level[e.target], level[e.source] + 1);
    }),
  );
  return { level, back };
}

function places(b: BlockJson, room: number): PlaceResult {
  const nodes = b.nodes ?? [];
  const edges = b.edges ?? [];
  const { level, back } = layers(b);
  const columns: DiagramNode[][] = [];
  const via = new Map<DiagramEdge, string[]>();
  nodes.forEach((n) => {
    (columns[level[n.id]] ??= []).push(n);
  });
  const links: [string, string, number][] = [];
  edges.forEach((e, i) => {
    if (back.has(e)) return;
    let from = e.source;
    for (let l = level[e.source] + 1; l < level[e.target]; l++) {
      const id = `via ${i} ${l}`;
      columns[l].push({ id, label: "", kind: "via" });
      via.set(e, [...(via.get(e) ?? []), id]);
      links.push([from, id, l - 1]);
      from = id;
    }
    links.push([from, e.target, level[e.target] - 1]);
  });
  const gap = Math.max(
    34,
    ...edges.filter((e) => !back.has(e)).map((e) => e.label.length * 7.6 + 20),
  );
  const isTall = columns.length * 100 + (columns.length - 1) * gap > room;
  const width = isTall
    ? 136
    : Math.max(
        100,
        Math.min(150, (room - (columns.length - 1) * gap) / columns.length),
      );
  columns.forEach((column, i) => {
    if (!i) return;
    const rank = (n: DiagramNode) => {
      const before = links
        .filter((l) => l[1] === n.id)
        .map(
          ([from, , at]) =>
            (columns[at].findIndex((m) => m.id === from) + 0.5) /
            columns[at].length,
        );
      return before.length
        ? before.reduce((a, v) => a + v, 0) / before.length
        : 0.5;
    };
    column.sort((m, n) => rank(m) - rank(n));
  });
  const most = Math.max(...columns.map((c) => c.length));
  const at: Record<string, [number, number]> = {};
  let w: number;
  let h: number;
  if (isTall) {
    const side = back.size ? 34 : 0;
    w = Math.max(room, most * (width + 44) + side);
    h = columns.length * 90;
    columns.forEach((c, i) =>
      c.forEach((n, j) => {
        at[n.id] = [
          (w - side) / 2 + (j - (c.length - 1) / 2) * (width + 44),
          i * 90 + NODE_HEIGHT / 2 + 2,
        ];
      }),
    );
  } else {
    const step = Math.min(
      width + 90,
      Math.max(width + gap, (room - width - 2) / Math.max(1, columns.length - 1)),
    );
    w = Math.max(room, step * (columns.length - 1) + width + 2);
    h = most * 78 + (back.size ? 26 : 2);
    columns.forEach((c, i) =>
      c.forEach((n, j) => {
        at[n.id] = [
          i * step + width / 2 + 1,
          most * 39 + (j - (c.length - 1) / 2) * 78,
        ];
      }),
    );
  }
  const within = (v: number, half: number, size: number) =>
    Math.min(size - half - 2, Math.max(half + 2, v));
  nodes.forEach((n) => {
    if (n.moved_x || n.moved_y)
      at[n.id] = [
        within(at[n.id][0] + (n.moved_x ?? 0), width / 2, w),
        within(at[n.id][1] + (n.moved_y ?? 0), NODE_HEIGHT / 2, h),
      ];
  });
  return { at, level, back, via, width, w, h, isTall };
}

function arrow(e: DiagramEdge, p: PlaceResult) {
  const [ax, ay] = p.at[e.source];
  const [bx, by] = p.at[e.target];
  const half = p.width / 2;
  const low = NODE_HEIGHT / 2;
  let d: string;
  let u: number;
  let v: number;
  let x: number;
  let y: number;
  let lx: number | undefined;
  let ly: number | undefined;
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
    let [px, py]: [number, number] = [ax, ay + low];
    for (const part of [
      ...(p.via.get(e) ?? []).map((id) => [
        p.at[id][0],
        p.at[id][1] - low,
        p.at[id][1] + low,
      ]),
      [x, y, y],
    ] as [number, number, number][]) {
      const [qx, qy, end] = part;
      const m = (py + qy) / 2;
      if (lx === undefined)
        [lx, ly] = [px === qx ? px + 30 : px + (qx - px) * 0.72, m + 5];
      d += `C${px} ${m} ${qx} ${m} ${qx} ${qy}L${qx} ${end}`;
      [px, py] = [qx, end];
    }
  } else {
    [x, y, u, v] = [bx - half, by, 1, 0];
    d = `M${ax + half} ${ay}`;
    let [px, py]: [number, number] = [ax + half, ay];
    for (const part of [
      ...(p.via.get(e) ?? []).map((id) => [
        p.at[id][0] - half,
        p.at[id][1],
        p.at[id][0] + half,
      ]),
      [x, y, x],
    ] as [number, number, number][]) {
      const [qx, qy, end] = part;
      const m = (px + qx) / 2;
      if (lx === undefined)
        [lx, ly] = [m, (py + qy) / 2 - (py === qy ? 8 : -5)];
      d += `C${m} ${py} ${m} ${qy} ${qx} ${qy}L${end} ${qy}`;
      [px, py] = [end, qy];
    }
  }
  const i = Math.max(1, p.level[e.target] * 2 - 1);
  const head = `M${x - u * 7 - v * 4.5} ${y - v * 7 + u * 4.5}L${x} ${y}L${x - u * 7 + v * 4.5} ${y - v * 7 + u * 4.5}`;
  return `<path class="e" style="--i:${i}" d="${d}${head}"/>${e.label ? `<text class="l" style="--i:${i}" x="${lx}" y="${ly}">${esc(e.label)}</text>` : ""}`;
}

function box(
  n: DiagramNode,
  p: PlaceResult,
  isNew: boolean,
  isChosen: boolean,
) {
  const [x, y] = p.at[n.id];
  const w = p.width;
  const h = NODE_HEIGHT;
  const l = x - w / 2;
  const t = y - h / 2;
  const lines: string[] = [];
  for (const word of n.label.split(/\s+/)) {
    if (
      lines.length &&
      `${lines.at(-1)} ${word}`.length <= w / 8.6
    )
      lines[lines.length - 1] += ` ${word}`;
    else lines.push(word);
  }
  if (lines.length > 2)
    lines.splice(1, lines.length, `${lines.slice(1).join(" ").slice(0, 12)}…`);
  const round = ["start", "end", "user"].includes(n.kind) ? h / 2 : 5;
  const shape =
    n.kind === "decision"
      ? `<path class="s" d="M${l} ${y}L${l + 14} ${t}H${l + w - 14}L${l + w} ${y}L${l + w - 14} ${t + h}H${l + 14}z"/>`
      : n.kind === "database"
        ? `<path class="s" d="M${l} ${t + 7}C${l} ${t - 3} ${l + w} ${t - 3} ${l + w} ${t + 7}V${t + h - 7}C${l + w} ${t + h + 3} ${l} ${t + h + 3} ${l} ${t + h - 7}z"/><path class="e" d="M${l} ${t + 7}C${l} ${t + 17} ${l + w} ${t + 17} ${l + w} ${t + 7}"/>`
        : `<rect class="s" x="${l}" y="${t}" width="${w}" height="${h}" rx="${round}"/>${n.kind === "queue" ? `<path class="e" d="M${l + w - 8} ${t}v${h}M${l + w - 16} ${t}v${h}"/>` : ""}`;
  const tx = x - (n.kind === "queue" ? 8 : 0);
  const ty =
    y + 5 + (n.kind === "database" ? 4 : 0) - (lines.length - 1) * 8.5;
  return `<g class="node ${esc(n.kind)} ${isNew ? "new" : ""} ${isChosen ? "on" : ""}" style="--i:${p.level[n.id] * 2}" data-node="${esc(n.id)}"><title>${esc(n.label)}</title>${shape}<text>${lines.map((q, j) => `<tspan x="${tx}" y="${ty + j * 17}">${esc(q)}</tspan>`).join("")}</text></g>`;
}

/** Draw a flowchart block into an element. */
export function drawDiagram(
  b: BlockJson,
  el: HTMLElement,
  newNodes: Set<string>,
  chosen: string | null,
) {
  const p = places(b, el.clientWidth - 2);
  const nodes = b.nodes ?? [];
  const edges = b.edges ?? [];
  el.innerHTML = `<svg class="dia" width="${p.w}" height="${p.h}" role="img" aria-label="${esc(b.title ?? "")}: ${esc(nodes.map((n) => n.label).join(", "))}">${edges.map((e) => arrow(e, p)).join("")}${nodes.map((n) => box(n, p, newNodes.has(n.id), chosen === n.id)).join("")}</svg>`;
}

/** Draw a line chart into an element. */
export function drawCurve(b: BlockJson, el: HTMLElement) {
  const points = b.points ?? [];
  const w = Math.max(300, el.clientWidth - 2);
  const h = 240;
  const left = 50;
  const right = w - 50;
  const values = points.map((p) => p.value);
  const top = Math.max(...values, 0);
  const low = Math.min(...values, 0);
  const span = top - low || 1;
  const x = (i: number) =>
    points.length > 1 ? left + (i * (right - left)) / (points.length - 1) : w / 2;
  const y = (v: number) => 34 + (1 - (v - low) / span) * (h - 80);
  el.innerHTML = `<svg class="dia" width="${w}" height="${h}" role="img" aria-label="${esc(b.title ?? "")}"><path class="curve" d="M${points.map((p, i) => `${x(i)} ${y(p.value)}`).join("L")}"/>${points.map((p, i) => `<circle class="dot ${p.is_marked ? "new" : ""}" cx="${x(i)}" cy="${y(p.value)}" r="${p.is_marked ? 7 : 4}"/><text x="${x(i)}" y="${y(p.value) - 14}">${esc(amount(p.value))}</text><text class="l" x="${x(i)}" y="${h - 8}">${esc(p.label)}</text>`).join("")}</svg>`;
}