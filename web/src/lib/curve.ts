import type { ChartBlock } from "../contract";
import { escapeHtml } from "./html";
import { amount } from "./utils";

const HEIGHT = 240;
const SIDE = 50; // room for the first and last label
const ABOVE = 34; // room for the numbers
const BELOW = 46; // room for the labels

/** Draw a line chart as SVG. */
export function drawCurve({ title, points }: ChartBlock, room: number) {
  const width = Math.max(300, room - 2);
  const values = points.map(({ value }) => value);
  const highest = Math.max(...values, 0);
  const span = highest - Math.min(...values, 0) || 1;
  const step = (width - 2 * SIDE) / Math.max(1, points.length - 1);
  const dots = points.map((point, index) => ({
    ...point,
    x: points.length > 1 ? SIDE + index * step : width / 2,
    y: ABOVE + ((highest - point.value) / span) * (HEIGHT - ABOVE - BELOW),
  }));
  const path = dots.map(({ x, y }) => `${x} ${y}`).join("L");
  const labels = dots.map(
    ({ x, y, value, label, is_marked }) =>
      `<circle class="${is_marked ? "dot new" : "dot"}" cx="${x}" cy="${y}" r="${is_marked ? 7 : 4}"/>` +
      `<text x="${x}" y="${y - 14}">${amount(value)}</text>` +
      `<text class="l" x="${x}" y="${HEIGHT - 8}">${escapeHtml(label)}</text>`,
  );
  return (
    `<svg class="dia" width="${width}" height="${HEIGHT}" role="img" aria-label="${escapeHtml(title)}">` +
    `<path class="curve" d="M${path}"/>${labels.join("")}</svg>`
  );
}
