import { useSyncExternalStore } from "react";
import type {
  Answers,
  BlockId,
  Hit,
  ListedPage,
  Mode,
  NoteId,
  NotesPage,
  OpenTasks,
  PageId,
  Place,
  RunningWork,
  SettingsPage,
  Speaker,
  StartPage,
} from "./contract";

export type AnyPage = Answers["open"]["page"];
export type Block = NotesPage["blocks"][number];

/** What the line at the bottom does. It is exactly one of these at a time. */
export type LineState =
  | { kind: "ready" }
  /** `started` tells whether the microphone opened. Letting go early waits for it. */
  | { kind: "listening"; end: "hold" | "click"; started: Promise<boolean> }
  | { kind: "transcribing" }
  | { kind: "asking"; text: string; target: Block | null };

/** Something that takes requests: an open note, or several notes together. */
export type Composer = {
  line: LineState;
  /** The text in the line. It stays while you speak, wait or point at a block. */
  draft: string;
};

/** The block that is chosen, and perhaps one box of its diagram. */
export type Selection = { block: BlockId; node: string | null };

export type OpenPage = Composer & {
  page: AnyPage;
  /** How far down it was read, for when it is shown again. */
  scroll: number;
  /** Whether it changed while another note was shown. */
  isNews: boolean;
  /** Whether something is dragged, so that empty sections show where it can go. */
  isMoving: boolean;
  isConversation: boolean;
  /** The note whose Why? is open. */
  explained: NoteId | null;
  /** The note that Up and Down have reached. */
  reached: NoteId | null;
  /** Notes that just changed, which are marked for a moment. */
  fresh: ReadonlySet<NoteId>;
  /** What is typed as new now, if anything. */
  adding: "note" | "task" | null;
  selection: Selection | null;
  /** The block that a request changed or made. `old` is null for a new one. */
  changed: { id: BlockId; old: Block | null } | null;
  /** How far the full pass is, and what it changed. */
  progress: string;
  pass: { summary: string; notes: NoteId[] } | null;
};

export type View =
  | { kind: "setup"; settings: SettingsPage; step: number }
  | { kind: "settings"; settings: SettingsPage }
  | { kind: "start" }
  | { kind: "page"; id: PageId };

/** A place to go back to. */
export type Visited = { kind: "start"; scroll: number } | { kind: "page"; id: PageId };

/** What the line is about. */
export type Scope = "note" | "several" | "all";

/** The line when it is about several notes. */
export type Many = Composer & {
  chosen: PageId[];
  /** Change every chosen note, or give one answer from all of them. */
  way: "each" | "one";
};

/** Something that ended, so that it can be looked up a moment later. */
export type Finished = { id: PageId; heading: string; text: string; isProblem: boolean };

export type Toast = {
  text: string;
  /** Offer to undo the last change of this page, or of the home page. */
  undo: { page: PageId } | "home" | null;
};

/** The call that is recorded, also while another page is open. */
export type Call = {
  id: PageId;
  app: string;
  begunAt: number;
  /** A problem with the recording, and one with the lines or notes. */
  trouble: string;
  delay: string;
  /** What the call waits for, and what is said now. */
  stage: string;
  caption: { speaker: Speaker; text: string } | null;
  /** The note that is typed now. */
  typed: string | null;
  isPanelOpen: boolean;
  isMarked: boolean;
  isEnding: boolean;
};

export type State = {
  /** Which pages are shown. Python remembers it. */
  mode: Mode;
  /** Null until Python has answered for the first time. */
  view: View | null;
  /** The notes that are open, in the order of their tabs. */
  tabs: OpenPage[];
  trail: Visited[];
  scope: Scope;
  many: Many;
  /** Everything that runs now, as Python reports it. */
  work: RunningWork[];
  finished: Finished[];
  place: Place;
  isNotchOpen: boolean;
  /** Null if Windows did not say what can be recorded. */
  start: StartPage | null;
  isStarting: boolean;
  search: string;
  pages: ListedPage[];
  hits: Hit[];
  tasks: OpenTasks;
  /** Whether tasks from long ago are shown too. */
  hasOlderTasks: boolean;
  call: Call | null;
  toast: Toast;
};

export const INITIAL: State = {
  mode: "work",
  view: null,
  tabs: [],
  trail: [],
  scope: "note",
  many: { chosen: [], way: "each", line: { kind: "ready" }, draft: "" },
  work: [],
  finished: [],
  place: "bottom",
  isNotchOpen: false,
  start: null,
  isStarting: false,
  search: "",
  pages: [],
  hits: [],
  tasks: { mine: [], theirs: [], older: 0 },
  hasOlderTasks: false,
  call: null,
  toast: { text: "", undo: null },
};

let state = INITIAL;
const listeners = new Set<() => void>();

export const current = () => state;

export function update(change: Partial<State>) {
  state = { ...state, ...change };
  listeners.forEach((listener) => listener());
}

/** Change the note that is shown, or another open one. If it was closed, nothing happens. */
export function updatePage(change: (open: OpenPage) => Partial<OpenPage>, id = shownId()) {
  if (!state.tabs.some(({ page }) => page.id === id)) return;
  update({
    tabs: state.tabs.map((tab) => (tab.page.id === id ? { ...tab, ...change(tab) } : tab)),
  });
}

/** Change the running call. If it has ended, there is nothing to change. */
export function updateCall(change: Partial<Call>) {
  if (state.call) update({ call: { ...state.call, ...change } });
}

const shownId = () => (state.view?.kind === "page" ? state.view.id : null);

export const findTab = (id: PageId | null) =>
  state.tabs.find(({ page }) => page.id === id) ?? null;

/** What to call a page in tabs and lists. */
export const nameOf = (page: AnyPage) =>
  page.state === "page"
    ? page.title || (page.is_call ? page.heading : "Untitled")
    : page.heading;

const NOTHING: Pick<RunningWork, "block" | "groups"> = { block: null, groups: [] };

/** The block or the headings that a request changes now. Until it is done they are locked, so
 * that the user and the model do not change the same thing. */
export const inWork = ({ id, mode }: NotesPage, work = state.work) =>
  work.find((one) => one.kind === "request" && one.id === id && one.mode === mode) ?? NOTHING;

/** Whether any part of this page is locked. */
export function isLocked(page: NotesPage) {
  const { block, groups } = inWork(page);
  return block !== null || groups.length > 0;
}

/** The note that is shown, if one is. */
export const openPage = () => findTab(shownId());

/** The page with notes that is open, if one is. */
export function openNotes() {
  const page = openPage()?.page;
  return page?.state === "page" ? page : null;
}

function subscribe(listener: () => void) {
  listeners.add(listener);
  return () => listeners.delete(listener);
}

/** Read the state, and draw again when it changes. */
export const useAppState = () => useSyncExternalStore(subscribe, current);
