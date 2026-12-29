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

/** The block that is chosen, and perhaps one box of its diagram. */
export type Selection = { block: BlockId; node: string | null };

export type OpenPage = {
  kind: "page";
  page: AnyPage;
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
  line: LineState;
  /** The text in the line. It stays while you speak, wait or point at a block. */
  draft: string;
  /** How far the full pass is, and what it changed. */
  progress: string;
  pass: { summary: string; notes: NoteId[] } | null;
};

export type View =
  | { kind: "setup"; settings: SettingsPage; step: number }
  | { kind: "settings"; settings: SettingsPage }
  | { kind: "start" }
  | OpenPage;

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
  /** Null if Windows did not say what can be recorded. */
  start: StartPage | null;
  isStarting: boolean;
  search: string;
  pages: ListedPage[];
  hits: Hit[];
  tasks: OpenTasks;
  call: Call | null;
  toast: string;
};

export const INITIAL: State = {
  mode: "work",
  view: null,
  start: null,
  isStarting: false,
  search: "",
  pages: [],
  hits: [],
  tasks: { mine: [], theirs: [], older: 0 },
  call: null,
  toast: "",
};

let state = INITIAL;
const listeners = new Set<() => void>();

export const current = () => state;

export function update(change: Partial<State>) {
  state = { ...state, ...change };
  listeners.forEach((listener) => listener());
}

/** Change the open page. If another view is open by now, there is nothing to change. */
export function updatePage(change: (open: OpenPage) => Partial<OpenPage>) {
  const open = openPage();
  if (open) update({ view: { ...open, ...change(open) } });
}

/** Change the running call. If it has ended, there is nothing to change. */
export function updateCall(change: Partial<Call>) {
  if (state.call) update({ call: { ...state.call, ...change } });
}

export const openPage = () => (state.view?.kind === "page" ? state.view : null);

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
