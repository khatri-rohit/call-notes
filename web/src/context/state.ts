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
  busy: string;
  hearing: "" | "hold" | "click";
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
  askTarget: string | null;
  askOld: BlockJson | null;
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
  busy: "",
  hearing: "",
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
  askTarget: null,
  askOld: null,
  livePage: null,
  markFlash: false,
  usingOpen: false,
});