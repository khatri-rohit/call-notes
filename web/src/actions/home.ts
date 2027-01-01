/** Moving and pinning on the home page. Python keeps the order, and the window asks for it. */
import type { HomeList } from "../contract";
import type { Drop } from "../lib/drag";
import { ask } from "../python";
import { hideToast, notify } from "../toast";
import { loadPages, loadTasks } from "./start";

/** What the order of a list is about: its keys from top to bottom, and which are pinned. */
export type Row = { key: string; is_pinned: boolean };

const MESSAGE_MS = 5000;

const loadList = (list: HomeList) => (list === "pages" ? loadPages() : loadTasks());

/** Where a row would stand among the others, or null where it may not: pins stay above the
 * rest, and the rest below the pins. */
export function placeFor(rows: Row[], key: string, { element, side }: Drop) {
  const others = rows.filter((row) => row.key !== key);
  const beside = others.findIndex((row) => row.key === element.dataset.key);
  return beside < 0 ? null : allowed(rows, key, beside + (side === "after" ? 1 : 0));
}

function allowed(rows: Row[], key: string, at: number) {
  const others = rows.filter((row) => row.key !== key);
  const pins = others.filter((row) => row.is_pinned).length;
  const isPinned = rows.some((row) => row.key === key && row.is_pinned);
  return at >= 0 && at <= others.length && (isPinned ? at <= pins : at >= pins) ? at : null;
}

/** Put a row at this place among the others. */
export async function moveRow(list: HomeList, rows: Row[], key: string, at: number | null) {
  if (at === null || at === rows.findIndex((row) => row.key === key)) return;
  const before = rows.filter((row) => row.key !== key)[at]?.key ?? null;
  if (!(await ask("move_at_home", list, key, before))) return;
  await loadList(list);
  notify("Moved", MESSAGE_MS, "home");
}

/** Move a row one place up or down, and keep the focus on its dots. */
export async function stepRow(list: HomeList, rows: Row[], key: string, step: 1 | -1) {
  const at = rows.findIndex((row) => row.key === key) + step;
  await moveRow(list, rows, key, allowed(rows, key, at));
  focusTool(list, key, ".handle");
}

export async function pinRow(list: HomeList, { key, is_pinned }: Row) {
  if (!(await ask("pin_at_home", list, key, !is_pinned))) return;
  await loadList(list);
  focusTool(list, key, ".pin");
  notify(is_pinned ? "No longer pinned" : "Pinned", MESSAGE_MS, "home");
}

export async function undoAtHome() {
  hideToast();
  if (await ask("undo_at_home")) await Promise.all([loadPages(), loadTasks()]);
}

/** A row that moved can lose the focus, which the next key needs. */
const focusTool = (list: HomeList, key: string, tool: string) =>
  document
    .querySelector<HTMLElement>(`[data-list="${list}"] [data-key="${CSS.escape(key)}"] ${tool}`)
    ?.focus();
