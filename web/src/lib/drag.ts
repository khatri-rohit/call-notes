import type { PointerEvent as ReactPointerEvent } from "react";
import { mainElement } from "./scroll";

const SMALLEST_MOVE = 5; // pixels. Less is a click by an unsteady hand
const EDGE = 70; // pixels from the end of the view, where it scrolls along
const SCROLL_STEP = 14;

/** Where something was let go: beside an item, or in a place that holds none. */
export type Drop = { element: HTMLElement; side: "before" | "after" | "inside" };

/** Drag what a handle belongs to. A copy follows the pointer, and a line shows where it would
 * go. Escape gives up. Nothing is moved here: onDrop asks for that. */
export function startDrag(
  { button, clientX, clientY, currentTarget }: ReactPointerEvent<HTMLElement>,
  {
    source,
    items,
    zones,
    label,
    canDrop = () => true,
    onStart,
    onEnd,
    onDrop,
  }: {
    source: HTMLElement | null;
    items: string;
    zones?: string;
    label: string;
    /** Whether it may go there. No line is shown where it may not. */
    canDrop?: (drop: Drop) => boolean;
    onStart?: () => void;
    onEnd?: () => void;
    onDrop: (drop: Drop) => void;
  },
) {
  if (button || !source) return;
  const handle = currentTarget;
  const listening = new AbortController();
  const options = { signal: listening.signal };
  const at = { x: clientX, y: clientY };
  let copy: HTMLElement | null = null;
  let drop: Drop | null = null;
  let scrolling: ReturnType<typeof setInterval>;

  const mark = (next: Drop | null) => {
    if (drop && drop.element !== next?.element) delete drop.element.dataset.drop;
    if (next) next.element.dataset.drop = next.side;
    drop = next;
  };

  const look = () => {
    if (!copy) return;
    copy.style.transform = `translate(${at.x + 14}px, ${at.y + 10}px)`;
    const below = document.elementFromPoint(at.x, at.y);
    const item = below?.closest<HTMLElement>(items);
    const zone = zones ? below?.closest<HTMLElement>(zones) : null;
    if (item) {
      const { top, height } = item.getBoundingClientRect();
      const next: Drop = { element: item, side: at.y > top + height / 2 ? "after" : "before" };
      mark(canDrop(next) ? next : null);
    } else mark(zone ? { element: zone, side: "inside" } : null);
  };

  const begin = () => {
    copy = document.createElement("div");
    copy.className = "drag-copy";
    copy.textContent = label;
    document.body.append(copy);
    source.dataset.dragging = "";
    handle.dataset.held = "";
    onStart?.();
    scrolling = setInterval(() => {
      const main = mainElement();
      if (!main) return;
      const { top, bottom } = main.getBoundingClientRect();
      const step = at.y < top + EDGE ? -SCROLL_STEP : at.y > bottom - EDGE ? SCROLL_STEP : 0;
      if (step) main.scrollTop += step;
      if (step) look();
    }, 16);
  };

  const end = (isDropped: boolean) => {
    listening.abort();
    clearInterval(scrolling);
    if (!copy) return;
    const last = drop;
    mark(null);
    copy.remove();
    delete source.dataset.dragging;
    delete handle.dataset.held;
    onEnd?.();
    if (isDropped && last) onDrop(last);
  };

  document.addEventListener(
    "pointermove",
    (event) => {
      Object.assign(at, { x: event.clientX, y: event.clientY });
      if (!copy && Math.hypot(at.x - clientX, at.y - clientY) >= SMALLEST_MOVE) begin();
      look();
    },
    options,
  );
  document.addEventListener("pointerup", () => end(true), options);
  document.addEventListener("pointercancel", () => end(false), options);
  document.addEventListener(
    "keydown",
    (event) => {
      if (event.key !== "Escape") return;
      event.stopPropagation();
      end(false);
    },
    { ...options, capture: true },
  );
}
