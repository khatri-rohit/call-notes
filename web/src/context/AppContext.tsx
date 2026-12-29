import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useLayoutEffect,
  useMemo,
  useRef,
  useState,
  type ReactNode,
  type RefObject,
} from "react";
import { api } from "../lib/api";
import { calm, cap, mmss } from "../lib/utils";
import type { AppEvent, PageJson, StartJson } from "../vite-env.d";
import {
  READY,
  chosenLabel,
  initialState,
  isWaiting,
  type AppState,
  type CallMeta,
  type ChangedMeta,
} from "./state";

type Patch = Partial<AppState> | ((s: AppState) => Partial<AppState>);

export type AppApi = {
  state: AppState;
  mainRef: RefObject<HTMLElement | null>;
  toast: (text: string, time?: number) => void;
  patch: (p: Patch) => void;
  redraw: () => void;
  openPage: (page: PageJson, more?: Patch) => void;
  openStart: () => Promise<void>;
  openSettings: () => Promise<void>;
  openSetup: () => Promise<void>;
  isLive: () => boolean;
  elapsed: () => number;
  loadStart: () => Promise<void>;
  loadPages: () => Promise<void>;
  loadTasks: (older?: boolean) => Promise<void>;
  markNow: () => Promise<void>;
  startCall: () => Promise<void>;
  endCall: () => Promise<void>;
  followCall: (problem?: string) => Promise<void>;
  change: (method: string, ...args: unknown[]) => Promise<Record<string, unknown> | null>;
  fold: (talk: boolean) => void;
  pick: (id: string | null, node?: string | null) => void;
  canAsk: () => boolean;
  using: (open: boolean) => void;
  addTyped: (text: string) => Promise<void>;
  captionNow: () => { text: string; isProblem: boolean };
  setScrollPreserve: () => void;
};

const AppContext = createContext<AppApi | null>(null);

export function useApp() {
  const ctx = useContext(AppContext);
  if (!ctx) throw new Error("useApp outside provider");
  return ctx;
}

const CAPTION_MS = 6000;

export function AppProvider({
  children,
  toastText,
  setToastText,
}: {
  children: ReactNode;
  toastText: string;
  setToastText: (t: string) => void;
}) {
  const [state, setState] = useState<AppState>(initialState);
  const stateRef = useRef(state);
  stateRef.current = state;
  const mainRef = useRef<HTMLElement | null>(null);
  const scrollPreserve = useRef<number | null>(null);
  const toastTimer = useRef<ReturnType<typeof setTimeout>>(undefined);
  const captionTimer = useRef<ReturnType<typeof setTimeout>>(undefined);
  const troubleTimer = useRef<ReturnType<typeof setTimeout>>(undefined);
  const toast = useCallback(
    (text: string, time = 2800) => {
      setToastText(text);
      clearTimeout(toastTimer.current);
      toastTimer.current = setTimeout(() => setToastText(""), time);
    },
    [setToastText],
  );

  const patch = useCallback((p: Patch) => {
    setState((s) => ({
      ...s,
      ...(typeof p === "function" ? p(s) : p),
    }));
  }, []);

  const setScrollPreserve = useCallback(() => {
    scrollPreserve.current = mainRef.current?.scrollTop ?? 0;
  }, []);

  useLayoutEffect(() => {
    if (scrollPreserve.current !== null && mainRef.current) {
      mainRef.current.scrollTop = scrollPreserve.current;
      scrollPreserve.current = null;
    }
  });

  const isLive = useCallback(
    () => !!stateRef.current.page?.is_live,
    [],
  );

  const elapsed = useCallback(() => {
    const c = stateRef.current.call;
    return c ? (Date.now() - c.begun) / 1000 : 0;
  }, []);

  const redraw = useCallback(() => {
    setScrollPreserve();
    setState((s) => ({ ...s }));
  }, [setScrollPreserve]);

  const loadStart = useCallback(async () => {
    const a = await api("start_page", toast);
    if (a) patch({ start: a as unknown as StartJson });
  }, [patch, toast]);

  const loadPages = useCallback(async () => {
    const a = await api("pages", toast, stateRef.current.search);
    if (a) patch({ pages: a.pages as AppState["pages"] });
  }, [patch, toast]);

  const loadTasks = useCallback(
    async (older = false) => {
      const a = await api("open_tasks", toast, older);
      if (a) patch({ tasks: a as unknown as AppState["tasks"] });
    },
    [patch, toast],
  );

  const openStart = useCallback(async () => {
    patch({
      view: "start",
      page: null,
      sel: null,
      node: null,
    });
    await Promise.all([loadStart(), loadPages(), loadTasks()]);
    if (stateRef.current.view === "start") {
      mainRef.current?.scrollTo(0, 0);
    }
  }, [loadPages, loadStart, loadTasks, patch]);

  const openPage = useCallback(
    (page: PageJson, more?: Patch) => {
      const extra =
        typeof more === "function" ? more(stateRef.current) : (more ?? {});
      setState((s) => ({
        ...s,
        view: "page",
        page,
        talk: false,
        openWhy: null,
        sel: null,
        node: null,
        changed: null,
        line: READY,
        draft: "",
        fresh: new Set(),
        ...extra,
      }));
      mainRef.current?.scrollTo({ top: 0, behavior: "instant" });
    },
    [],
  );

  const hold = useCallback(() => {
    const asked = stateRef.current.page?.id;
    return () => stateRef.current.page?.id === asked;
  }, []);

  const change = useCallback(
    async (method: string, ...args: unknown[]) => {
      const isStill = hold();
      const pageId = stateRef.current.page?.id;
      if (!pageId) return null;
      const a = await api(method as Parameters<typeof api>[0], toast, pageId, ...args);
      if (!isStill()) return null;
      if (a?.page) {
        setScrollPreserve();
        setState((s) => ({
          ...s,
          page: a.page as PageJson,
          draft: s.node ? "" : s.draft,
          node: null,
          changed: null,
          sel: s.sel && (a.page as PageJson).blocks?.some((b) => b.id === s.sel)
            ? s.sel
            : null,
        }));
      }
      return a;
    },
    [hold, setScrollPreserve, toast],
  );

  const markNow = useCallback(async () => {
    if (!isLive()) return;
    const pageId = stateRef.current.page?.id;
    if (!pageId) return;
    const a = await api("mark", toast, pageId);
    if (a?.page) {
      const page = a.page as PageJson;
      const fresh = new Set(page.notes.slice(-1).map((n) => n.id));
      patch({ page, fresh, markFlash: true });
      setTimeout(() => patch({ markFlash: false }), 500);
    }
  }, [isLive, patch, toast]);

  const followCall = useCallback(
    async (problem?: string) => {
      if (problem) toast(problem, 9000);
      const a = await api("call_state", toast);
      if (!a) return;
      if (a.call) {
        const page = a.page as PageJson;
        const call = a.call as { app: string; seconds: number };
        const isNew = stateRef.current.call?.id !== page.id;
        const meta: CallMeta = {
          id: page.id,
          app: call.app,
          begun: Date.now() - call.seconds * 1000,
        };
        patch({
          call: meta,
          ...(isNew ? { trouble: "", caption: null, stage: "" } : {}),
        });
        if (!stateRef.current.start) await loadStart();
        openPage(page);
        return;
      }
      const ended = stateRef.current.call;
      const wasOpen = isLive();
      patch({ call: null });
      if (!ended) return;
      if (!wasOpen) {
        if (stateRef.current.view === "start") await openStart();
        return;
      }
      const opened = await api("open", toast, ended.id);
      if (opened?.page) openPage(opened.page as PageJson);
      else await openStart();
    },
    [isLive, loadStart, openPage, openStart, patch, toast],
  );

  const startCall = useCallback(async () => {
    if (!(await api("start_call", toast))) return;
  }, [toast]);

  const endCall = useCallback(async () => {
    await api("end_call", toast);
  }, [toast]);

  const openSettings = useCallback(async () => {
    const a = await api("settings_page", toast);
    if (a) patch({ settings: a as AppState["settings"], view: "settings", page: null });
  }, [patch, toast]);

  const openSetup = useCallback(async () => {
    const a = await api("settings_page", toast);
    if (a)
      patch({
        settings: a as AppState["settings"],
        view: "setup",
        setupStep: 0,
        page: null,
      });
  }, [patch, toast]);

  const fold = useCallback(
    (talk: boolean) => {
      if (stateRef.current.talk === talk) return;
      patch((s) => ({
        talk,
        openWhy: null,
        draft: s.node ? "" : s.draft,
        sel: null,
        node: null,
      }));
      if (mainRef.current) {
        mainRef.current.scrollTop = isLive() ? 1e6 : 0;
      }
    },
    [isLive, patch],
  );

  const pick = useCallback(
    (id: string | null, node: string | null = null) => {
      const s = stateRef.current;
      if (s.sel === id && s.node === node) return;
      // A chosen box has its name in the line. A request stays when you point at a block.
      const draft = node
        ? (chosenLabel({ page: s.page, sel: id, node }) ?? "")
        : s.node
          ? ""
          : s.draft;
      patch({ sel: id, node, draft });
    },
    [patch],
  );

  const canAsk = useCallback(() => {
    const s = stateRef.current;
    return s.view === "page" && s.page?.state === "page" && !s.page.is_live && s.line.kind === "ready";
  }, []);

  const using = useCallback(
    (open: boolean) => {
      patch({ usingOpen: open });
    },
    [patch],
  );

  const addTyped = useCallback(
    async (text: string) => {
      const words = text.trim();
      patch({ adding: null });
      if (!words || !isLive()) return;
      const pageId = stateRef.current.page?.id;
      if (!pageId) return;
      const a = await api("add_note", toast, pageId, words);
      if (a?.page) patch({ page: a.page as PageJson });
    },
    [isLive, patch, toast],
  );

  const captionNow = useCallback(() => {
    const s = stateRef.current;
    const page = s.page;
    if (s.trouble) return { text: s.trouble, isProblem: true };
    if (s.status) return { text: s.status, isProblem: true };
    if (s.caption && page)
      return {
        text: `${cap(s.caption.speaker === "Me" ? "Me" : page.them)}: ${s.caption.text}`,
        isProblem: false,
      };
    return { text: s.stage || "Listening", isProblem: false };
  }, []);

  const hearLine = useCallback(
    (line: { speaker: string; text: string; start: number }) => {
      patch({ caption: line, stage: "" });
      clearTimeout(captionTimer.current);
      captionTimer.current = setTimeout(() => {
        patch({ caption: null });
      }, CAPTION_MS * 1000);
      const p = stateRef.current.page;
      if (!isLive() || !p) return;
      const known = p.lines.some(
        (l) =>
          l.start === line.start &&
          l.speaker === line.speaker &&
          l.text === line.text,
      );
      if (known) return;
      const lines = [...p.lines, line].sort((a, b) => a.start - b.start);
      patch({ page: { ...p, lines } });
    },
    [isLive, patch],
  );

  const hearNotes = useCallback(
    (event: AppEvent) => {
      if (!event.page) return;
      setScrollPreserve();
      const end =
        mainRef.current &&
        mainRef.current.scrollHeight -
          mainRef.current.scrollTop -
          mainRef.current.clientHeight <
          160;
      const y = mainRef.current?.scrollTop ?? 0;
      const fresh = new Set(event.new ?? []);
      patch({ page: event.page, fresh });
      if (stateRef.current.talk) {
        if (end) mainRef.current?.scrollTo({ top: 1e6, behavior: calm().matches ? "instant" : "smooth" });
        else if (mainRef.current) mainRef.current.scrollTop = y;
      } else if (mainRef.current) mainRef.current.scrollTop = y;
      const mine = fresh;
      setTimeout(() => {
        if (stateRef.current.fresh !== mine) return;
        patch({ fresh: new Set() });
      }, 3600);
    },
    [patch, setScrollPreserve],
  );

  const receive = useCallback(
    (event: AppEvent) => {
      const s = stateRef.current;
      const page = s.page;
      const isOpen = page && event.page && page.id === event.page.id;
      switch (event.type) {
        case "line":
          if (event.line) hearLine(event.line);
          return;
        case "hearing":
          if (event.speaker != null && event.text != null)
            hearLine({
              speaker: event.speaker,
              text: event.text,
              start: 0,
            });
          return;
        case "notes":
          if (s.call) {
            patch({ livePage: event.page ?? null });
            if (isLive() && event.page) hearNotes(event);
          }
          return;
        case "status":
          patch({ status: event.reason || "" });
          return;
        case "asked": {
          if (s.line.kind !== "asking") return;
          const { target, old } = s.line;
          patch({ line: READY });
          if (event.error) {
            toast(event.error, 7000);
            return;
          }
          if (!event.page) return;
          const changed: ChangedMeta | null = event.changed
            ? {
                id: String(event.changed),
                old: target ? old : null,
              }
            : null;
          setScrollPreserve();
          setState((st) => ({
            ...st,
            changed,
            page: event.page as PageJson,
            talk: false,
            sel: target ? st.sel : null,
            draft: "",
          }));
          return;
        }
        case "trouble": {
          patch({ trouble: event.text ?? "" });
          clearTimeout(troubleTimer.current);
          if (event.text && !event.is_lasting)
            troubleTimer.current = setTimeout(() => patch({ trouble: "" }), 9000);
          return;
        }
        case "switched":
          if (isLive() && event.text && page) {
            patch({
              page: {
                ...page,
                changes: [
                  ...page.changes,
                  { at: elapsed(), text: event.text },
                ],
              },
            });
          }
          patch({
            trouble: event.text?.startsWith("Unplugged") ? event.text : "",
          });
          void loadStart();
          return;
        case "stage":
          if (s.call) patch({ stage: event.text ?? "" });
          return;
        case "progress":
          if (page?.id === event.id)
            patch({
              page: { ...page, progress: event.text ?? "" } as PageJson,
            });
          return;
        case "improved":
          if (event.problem)
            toast(
              `${toastText} ${event.problem}`.trim(),
              9000,
            );
          patch({
            pass: event.pass ?? "",
            passIds: Array.isArray(event.changed)
              ? event.changed
              : event.changed
                ? [event.changed]
                : [],
          });
          if (
            isOpen &&
            !isWaiting(s.line) &&
            !(document.activeElement as HTMLElement | null)?.isContentEditable
          ) {
            setScrollPreserve();
            patch({ page: event.page as PageJson });
          } else if (isOpen && page) {
            patch({
              page: { ...page, is_improving: false },
              waiting: event.page as PageJson,
            });
          }
          if (s.view === "start") void loadPages();
          return;
        case "call":
          void followCall(event.problem);
          return;
        case "problem":
          toast(event.text ?? "", 9000);
          return;
      }
    },
    [
      elapsed,
      followCall,
      hearLine,
      hearNotes,
      isLive,
      loadPages,
      loadStart,
      patch,
      setScrollPreserve,
      toast,
      toastText,
    ],
  );

  useEffect(() => {
    window.receive = receive;
    return () => {
      delete window.receive;
    };
  }, [receive]);

  const begin = useCallback(async () => {
    const a = await api("call_state", toast);
    if (a?.call) {
      await followCall();
      return;
    }
    const setup = await api("settings_page", toast);
    if (setup?.needs_setup) {
      patch({ settings: setup as AppState["settings"] });
      await openSetup();
      return;
    }
    await openStart();
  }, [followCall, openSetup, openStart, patch, toast]);

  useEffect(() => {
    let hasBegun = false;
    const tryBegin = () => {
      if (
        !hasBegun &&
        document.readyState === "complete" &&
        window.pywebview?.api
      ) {
        hasBegun = true;
        void begin();
      }
    };
    window.addEventListener("load", tryBegin);
    window.addEventListener("pywebviewready", tryBegin);
    tryBegin();
    return () => {
      window.removeEventListener("load", tryBegin);
      window.removeEventListener("pywebviewready", tryBegin);
    };
  }, [begin]);

  useEffect(() => {
    const iv = setInterval(() => {
      if (!isLive()) return;
      /* timer display in FooterLine */
    }, 500);
    return () => clearInterval(iv);
  }, [isLive]);

  const value = useMemo<AppApi>(
    () => ({
      state,
      mainRef,
      toast,
      patch,
      redraw,
      openPage,
      openStart,
      openSettings,
      openSetup,
      isLive,
      elapsed,
      loadStart,
      loadPages,
      loadTasks,
      markNow,
      startCall,
      endCall,
      followCall,
      change,
      fold,
      pick,
      canAsk,
      using,
      addTyped,
      captionNow,
      setScrollPreserve,
    }),
    [
      state,
      toast,
      patch,
      redraw,
      openPage,
      openStart,
      openSettings,
      openSetup,
      isLive,
      elapsed,
      loadStart,
      loadPages,
      loadTasks,
      markNow,
      startCall,
      endCall,
      followCall,
      change,
      fold,
      pick,
      canAsk,
      using,
      addTyped,
      captionNow,
      setScrollPreserve,
    ],
  );

  return <AppContext.Provider value={value}>{children}</AppContext.Provider>;
}

export { mmss };