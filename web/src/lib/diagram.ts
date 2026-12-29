import type { DiagramBlock, Edge, Node } from "../contract";
import { escapeHtml } from "./html";

const NODE_HEIGHT = 50;
const HALF_HEIGHT = NODE_HEIGHT / 2;
const LETTER_WIDTH = 8.6;

type Point = [x: number, y: number];

/** Where everything is. Level 0 is where the diagram begins. */
type Layout = {
  centres: Record<string, Point>;
  level: Record<string, number>;
  /** Arrows that lead back to an earlier box. */
  back: Set<Edge>;
  /** The free places that a long arrow passes, one for each level in between. */
  via: Map<Edge, string[]>;
  nodeWidth: number;
  width: number;
  height: number;
  /** Whether the diagram runs from top to bottom, because it is too wide otherwise. */
  isTall: boolean;
};

/** Give each box the level after the last box that leads to it. */
function findLevels({ nodes, edges }: DiagramBlock) {
  const back = new Set<Edge>();
  const level = Object.fromEntries(nodes.map((node) => [node.id, 0]));
  const state: Record<string, "open" | "done"> = {};
  const walk = (id: string) => {
    state[id] = "open";
    for (const edge of edges.filter(({ source }) => source === id)) {
      if (state[edge.target] === "open") back.add(edge);
      else if (!state[edge.target]) walk(edge.target);
    }
    state[id] = "done";
  };
  const targets = new Set(edges.map((edge) => edge.target));
  const beginnings = nodes.filter((node) => !targets.has(node.id));
  for (const { id } of [...beginnings, ...nodes]) if (!state[id]) walk(id);
  // The longest way has at most as many steps as there are boxes.
  for (let step = 0; step < nodes.length; step++)
    for (const edge of edges)
      if (!back.has(edge))
        level[edge.target] = Math.max(level[edge.target], level[edge.source] + 1);
  return { level, back };
}

/** Put the boxes of a level, and the places for long arrows, in an order with few crossings. */
function findColumns({ nodes, edges }: DiagramBlock, level: Layout["level"], back: Set<Edge>) {
  const columns: string[][] = [];
  for (const { id } of nodes) (columns[level[id]] ??= []).push(id);
  const via: Layout["via"] = new Map();
  const before: Record<string, string[]> = {};
  const link = (from: string, to: string) => (before[to] ??= []).push(from);
  edges.forEach((edge, index) => {
    if (back.has(edge)) return;
    const places: string[] = [];
    for (let at = level[edge.source] + 1; at < level[edge.target]; at++) {
      const place = `via ${index} ${at}`;
      columns[at].push(place);
      places.push(place);
    }
    via.set(edge, places);
    const way = [edge.source, ...places, edge.target];
    way.slice(1).forEach((to, step) => link(way[step], to));
  });
  columns.slice(1).forEach((column, index) => {
    const previous = columns[index];
    const rank = (id: string) => {
      const places = (before[id] ?? []).map(
        (from) => (previous.indexOf(from) + 0.5) / previous.length,
      );
      if (!places.length) return 0.5;
      return places.reduce((sum, place) => sum + place, 0) / places.length;
    };
    const ranks = new Map(column.map((id) => [id, rank(id)]));
    column.sort((one, other) => ranks.get(one)! - ranks.get(other)!);
  });
  return { columns, via };
}

const between = (value: number, lowest: number, highest: number) =>
  Math.min(highest, Math.max(lowest, value));

function arrange(block: DiagramBlock, room: number): Layout {
  const { level, back } = findLevels(block);
  const { columns, via } = findColumns(block, level, back);
  const most = Math.max(...columns.map((column) => column.length));
  const labels = block.edges.filter((edge) => !back.has(edge)).map(({ label }) => label.length);
  const gap = Math.max(34, ...labels.map((length) => length * 7.6 + 20));
  const gaps = (columns.length - 1) * gap;
  const isTall = columns.length * 100 + gaps > room;

  const centres: Layout["centres"] = {};
  const placeAll = (centreOf: (index: number, fromMiddle: number) => Point) =>
    columns.forEach((column, index) =>
      column.forEach((id, row) => {
        centres[id] = centreOf(index, row - (column.length - 1) / 2);
      }),
    );
  let [nodeWidth, width, height] = [0, 0, 0];
  if (isTall) {
    nodeWidth = 136;
    const besides = back.size ? 34 : 0; // for the arrows that lead back
    width = Math.max(room, most * (nodeWidth + 44) + besides);
    height = columns.length * 90;
    placeAll((index, fromMiddle) => [
      (width - besides) / 2 + fromMiddle * (nodeWidth + 44),
      index * 90 + HALF_HEIGHT + 2,
    ]);
  } else {
    nodeWidth = between((room - gaps) / columns.length, 100, 150);
    const widest = (room - nodeWidth - 2) / Math.max(1, columns.length - 1);
    const step = Math.min(nodeWidth + 90, Math.max(nodeWidth + gap, widest));
    width = Math.max(room, step * (columns.length - 1) + nodeWidth + 2);
    height = most * 78 + (back.size ? 26 : 2);
    placeAll((index, fromMiddle) => [
      index * step + nodeWidth / 2 + 1,
      most * 39 + fromMiddle * 78,
    ]);
  }
  for (const { id, moved_x, moved_y } of block.nodes) {
    if (!moved_x && !moved_y) continue;
    const [x, y] = centres[id];
    const [sides, ends] = [nodeWidth / 2 + 2, HALF_HEIGHT + 2];
    centres[id] = [
      between(x + moved_x, sides, width - sides),
      between(y + moved_y, ends, height - ends),
    ];
  }
  return { centres, level, back, via, nodeWidth, width, height, isTall };
}

/** An arrow: its line, where and in which direction it ends, and where its label goes. */
type Arrow = { line: string; end: Point; direction: Point; label: Point };

function arrowBack(edge: Edge, layout: Layout): Arrow {
  const [fromX, fromY] = layout.centres[edge.source];
  const [toX, toY] = layout.centres[edge.target];
  if (layout.isTall) {
    const side = layout.nodeWidth / 2;
    const besides = Math.max(fromX, toX) + side + 24;
    const curve = `C${besides + 8} ${fromY} ${besides + 8} ${toY} ${toX + side} ${toY}`;
    return {
      line: `M${fromX + side} ${fromY}${curve}`,
      end: [toX + side, toY],
      direction: [-1, 0],
      label: [besides, (fromY + toY) / 2],
    };
  }
  const below = Math.max(fromY, toY) + HALF_HEIGHT + 28;
  const curve = `C${fromX} ${below} ${toX} ${below} ${toX} ${toY + HALF_HEIGHT}`;
  return {
    line: `M${fromX} ${fromY + HALF_HEIGHT}${curve}`,
    end: [toX, toY + HALF_HEIGHT],
    direction: [0, -1],
    label: [(fromX + toX) / 2, below],
  };
}

function arrowDown(edge: Edge, layout: Layout): Arrow {
  const [fromX, fromY] = layout.centres[edge.source];
  const places = [...(layout.via.get(edge) ?? []), edge.target].map((id) => layout.centres[id]);
  let [x, y]: Point = [fromX, fromY + HALF_HEIGHT];
  let line = `M${x} ${y}`;
  const [firstX, firstY] = places[0];
  const labelX = x === firstX ? x + 30 : x + (firstX - x) * 0.72;
  const label: Point = [labelX, (y + firstY - HALF_HEIGHT) / 2 + 5];
  for (const [nextX, nextY] of places) {
    const top = nextY - HALF_HEIGHT;
    const middle = (y + top) / 2;
    line += `L${x} ${y}C${x} ${middle} ${nextX} ${middle} ${nextX} ${top}`;
    [x, y] = [nextX, nextY + HALF_HEIGHT]; // a long arrow goes on below this place
  }
  const [toX, toY] = layout.centres[edge.target];
  return { line, end: [toX, toY - HALF_HEIGHT], direction: [0, 1], label };
}

function arrowRight(edge: Edge, layout: Layout): Arrow {
  const side = layout.nodeWidth / 2;
  const [fromX, fromY] = layout.centres[edge.source];
  const places = [...(layout.via.get(edge) ?? []), edge.target].map((id) => layout.centres[id]);
  let [x, y]: Point = [fromX + side, fromY];
  let line = `M${x} ${y}`;
  const [firstX, firstY] = places[0];
  const labelY = (y + firstY) / 2 + (y === firstY ? -8 : 5);
  const label: Point = [(x + firstX - side) / 2, labelY];
  for (const [nextX, nextY] of places) {
    const left = nextX - side;
    const middle = (x + left) / 2;
    line += `L${x} ${y}C${middle} ${y} ${middle} ${nextY} ${left} ${nextY}`;
    [x, y] = [nextX + side, nextY]; // a long arrow goes on behind this place
  }
  const [toX, toY] = layout.centres[edge.target];
  return { line, end: [toX - side, toY], direction: [1, 0], label };
}

function drawArrow(edge: Edge, layout: Layout) {
  const shape = layout.back.has(edge) ? arrowBack : layout.isTall ? arrowDown : arrowRight;
  const { line, end, direction, label } = shape(edge, layout);
  const [[x, y], [right, down]] = [end, direction];
  const corner = (side: 1 | -1) =>
    `${x - right * 7 + side * down * 4.5} ${y - down * 7 - side * right * 4.5}`;
  const head = `M${corner(-1)}L${x} ${y}L${corner(1)}`;
  const place = `--i:${Math.max(1, layout.level[edge.target] * 2 - 1)}`;
  const text =
    edge.label &&
    `<text class="l" style="${place}" x="${label[0]}" y="${label[1]}">${escapeHtml(edge.label)}</text>`;
  return `<path class="e" style="${place}" d="${line}${head}"/>${text}`;
}

/** Break a label into at most two lines. */
function breakLabel(label: string, width: number) {
  const lines: string[] = [];
  for (const word of label.split(/\s+/)) {
    const longer = `${lines.at(-1)} ${word}`;
    if (lines.length && longer.length <= width / LETTER_WIDTH) lines[lines.length - 1] = longer;
    else lines.push(word);
  }
  if (lines.length <= 2) return lines;
  return [lines[0], `${lines.slice(1).join(" ").slice(0, 12)}…`];
}

function outline(kind: Node["kind"], [x, y]: Point, width: number) {
  const [left, right] = [x - width / 2, x + width / 2];
  const [top, bottom] = [y - HALF_HEIGHT, y + HALF_HEIGHT];
  if (kind === "decision")
    return `<path class="s" d="M${left} ${y}L${left + 14} ${top}H${right - 14}L${right} ${y}L${right - 14} ${bottom}H${left + 14}z"/>`;
  if (kind === "database")
    return (
      `<path class="s" d="M${left} ${top + 7}C${left} ${top - 3} ${right} ${top - 3} ${right} ${top + 7}V${bottom - 7}C${right} ${bottom + 3} ${left} ${bottom + 3} ${left} ${bottom - 7}z"/>` +
      `<path class="e" d="M${left} ${top + 7}C${left} ${top + 17} ${right} ${top + 17} ${right} ${top + 7}"/>`
    );
  const isRound = kind === "start" || kind === "end" || kind === "user";
  const stripes =
    kind === "queue"
      ? `<path class="e" d="M${right - 8} ${top}v${NODE_HEIGHT}M${right - 16} ${top}v${NODE_HEIGHT}"/>`
      : "";
  return `<rect class="s" x="${left}" y="${top}" width="${width}" height="${NODE_HEIGHT}" rx="${isRound ? HALF_HEIGHT : 5}"/>${stripes}`;
}

function drawNode({ id, label, kind }: Node, layout: Layout, isNew: boolean) {
  const [x, y] = layout.centres[id];
  const lines = breakLabel(label, layout.nodeWidth);
  const textX = kind === "queue" ? x - 8 : x;
  const firstY = y + (kind === "database" ? 9 : 5) - (lines.length - 1) * 8.5;
  const text = lines.map(
    (words, index) =>
      `<tspan x="${textX}" y="${firstY + index * 17}">${escapeHtml(words)}</tspan>`,
  );
  return (
    `<g class="node ${kind}${isNew ? " new" : ""}" style="--i:${layout.level[id] * 2}" data-node="${escapeHtml(id)}">` +
    `<title>${escapeHtml(label)}</title>${outline(kind, [x, y], layout.nodeWidth)}<text>${text.join("")}</text></g>`
  );
}

/** Draw a diagram as SVG. Boxes that the old one did not have are marked. */
export function drawDiagram(block: DiagramBlock, old: DiagramBlock | null, room: number) {
  const layout = arrange(block, room - 2);
  const isNew = ({ id, label }: Node) =>
    old !== null && !old.nodes.some((node) => node.id === id && node.label === label);
  const names = block.nodes.map((node) => node.label).join(", ");
  return (
    `<svg class="dia" width="${layout.width}" height="${layout.height}" role="img" aria-label="${escapeHtml(`${block.title}: ${names}`)}">` +
    block.edges.map((edge) => drawArrow(edge, layout)).join("") +
    block.nodes.map((node) => drawNode(node, layout, isNew(node))).join("") +
    "</svg>"
  );
}
