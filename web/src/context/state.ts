import type { Found } from "../contract";
import type {
  BlockJson,
  PageJson,
  PageListItem,
  SettingsJson,
  StartJson,
  TasksJson,
} from "../vite-env.d";

export type View = "setup" | "settings" | "start" | "page" | "";

export type CallMeta = { id: string; app: string; begun: number };

export type ChangedMeta = { id: string; old: BlockJson | null };

/** What the line at the bottom does. It is exactly one of these at a time. */
export type LineState =
  | { kind: "ready" }
  | {
      kind: "listening";
      end: "hold" | "click";
      /** Whether the microphone opened. Letting go early waits for it. */
      started: Promise<boolean>;
    }
  | { kind: "transcribing" }
  | { kind: "asking"; text: string; target: string | null; old: BlockJson | null };

export const READY: LineState = { kind: "ready" };

/** Whether an answer is on its way, so that the page must not change under it. */
export const isWaiting = (line: LineState) =>
  line.kind === "transcribing" || line.kind === "asking";

/** The name of the chosen box of a diagram, if one is chosen. */
export const chosenLabel = (s: Pick<AppState, "page" | "sel" | "node">) =>
  s.page?.blocks
    .find((b) => b.id === s.sel)
    ?.nodes?.find((n) => n.id === s.node)?.label;

export type AppState = {
  view: View;
  start: StartJson | null;
  pages: PageListItem[];
  search: string;
  page: PageJson | null;
  call: CallMeta | null;
  talk: boolean;
  openWhy: string | null;
  fresh: Set<string>;
  sel: string | null;
  node: string | null;
  changed: ChangedMeta | null;
  line: LineState;
  /** The text in the line. It stays while you speak, wait or point at a block. */
  draft: string;
  trouble: string;
  caption: { speaker: string; text: string } | null;
  status: string;
  pass: string;
  tasks: TasksJson;
  hits: Found[];
  settings: SettingsJson | null;
  setupStep: number;
  adding: string | null;
  noteAt: number;
  passIds: string[];
  stage: string;
  waiting: PageJson | null;
  livePage: PageJson | null;
  markFlash: boolean;
  usingOpen: boolean;
};

export const initialTasks = (): TasksJson => ({
  mine: [],
  theirs: [],
  older: 0,
});

export const initialState = (): AppState => ({
  view: "",
  start: null,
  pages: [],
  search: "",
  page: null,
  call: null,
  talk: false,
  openWhy: null,
  fresh: new Set(),
  sel: null,
  node: null,
  changed: null,
  line: READY,
  draft: "",
  trouble: "",
  caption: null,
  status: "",
  pass: "",
  tasks: initialTasks(),
  hits: [],
  settings: null,
  setupStep: 0,
  adding: null,
  noteAt: -1,
  passIds: [],
  stage: "",
  waiting: null,
  livePage: null,
  markFlash: false,
  usingOpen: false,
});