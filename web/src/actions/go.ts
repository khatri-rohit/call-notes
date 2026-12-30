/** Going from one view to another, and back. Every open note keeps its place and its draft. */
import { flushSync } from "react-dom";
import type { PageId } from "../contract";
import { mainElement } from "../lib/scroll";
import {
  current,
  findTab,
  INITIAL,
  update,
  updatePage,
  type AnyPage,
  type OpenPage,
  type View,
  type Visited,
} from "../state";

const MOST_TABS = 8;
const MOST_STEPS = 30;

const NEW_TAB: Omit<OpenPage, "page"> = {
  scroll: 0,
  isNews: false,
  isMoving: false,
  isConversation: false,
  explained: null,
  reached: null,
  fresh: new Set(),
  adding: null,
  selection: null,
  changed: null,
  line: { kind: "ready" },
  draft: "",
  progress: "",
  pass: null,
};

const isLive = (page: AnyPage) => page.state === "page" && page.is_live;

/** Where the user is now, if it is worth going back to. */
function here(): Visited | null {
  const { view } = current();
  if (view?.kind === "page") return view;
  return view?.kind === "start" ? { kind: "start", scroll: scrolled() } : null;
}

const scrolled = () => mainElement()?.scrollTop ?? 0;

/** Show a view. Unless this is a way back, the one before is remembered. */
export function go(view: View, { isBack = false, scroll = 0 } = {}) {
  const from = here();
  const isSame =
    from?.kind === view.kind && (view.kind !== "page" || (from as typeof view).id === view.id);
  if (from?.kind === "page" && !isSame)
    updatePage(() => ({ scroll: scrolled(), isMoving: false }));
  const { trail } = current();
  flushSync(() =>
    update({
      view,
      trail: from && !isBack && !isSame ? [...trail, from].slice(-MOST_STEPS) : trail,
      isNotchOpen: false,
    }),
  );
  if (view.kind === "page") updatePage(() => ({ isNews: false }));
  const main = mainElement();
  if (main && !isSame) main.scrollTop = scroll;
}

/** Open a page in a tab, or show it in the one that it has already. */
export function putTab(page: AnyPage) {
  const old = findTab(page.id);
  // The page of a call that just ended begins anew, as a finished one.
  if (old && isLive(old.page) === isLive(page)) return updatePage(() => ({ page }), page.id);
  const others = current().tabs.filter((tab) => tab.page.id !== page.id);
  update({ tabs: [...makeRoom(others), { ...NEW_TAB, page }] });
}

/** Close the oldest tab that holds nothing unfinished, if there are too many. */
function makeRoom(tabs: OpenPage[]) {
  if (tabs.length < MOST_TABS) return tabs;
  const { view } = current();
  const idle = tabs.find(
    ({ page, line, draft }) =>
      line.kind === "ready" &&
      !draft &&
      !isLive(page) &&
      !(view?.kind === "page" && view.id === page.id),
  );
  return tabs.filter((tab) => tab !== idle);
}

/** Forget a page that is closed, deleted or moved. */
export function dropTab(id: PageId) {
  update({
    tabs: current().tabs.filter(({ page }) => page.id !== id),
    trail: current().trail.filter((step) => step.kind !== "page" || step.id !== id),
    many: {
      ...current().many,
      chosen: current().many.chosen.filter((other) => other !== id),
    },
  });
}

/** Forget everything of a mode that is left. */
export const dropAll = () =>
  update({
    tabs: INITIAL.tabs,
    trail: INITIAL.trail,
    scope: INITIAL.scope,
    many: INITIAL.many,
  });

/** Take the last step off the way that was gone. */
export function lastStep() {
  const { trail } = current();
  update({ trail: trail.slice(0, -1) });
  return trail.at(-1) ?? null;
}
