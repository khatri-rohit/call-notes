import { useEffect, useRef } from "react";
import { useApp } from "../context/AppContext";
import { api } from "../lib/api";
import type { PageJson, SettingsJson } from "../vite-env.d";

export function useGlobalHandlers() {
  const app = useApp();
  const {
    state,
    toast,
    patch,
    openStart,
    openSettings,
    openPage,
    startCall,
    markNow,
    followCall,
    endCall,
    change,
    fold,
    pick,
    canAsk,
    isLive,
    loadStart,
    loadTasks,
    addTyped,
    using,
    redraw,
    setScrollPreserve,
  } = app;
  const spokenRef = useRef<Promise<Record<string, unknown> | null> | null>(null);
  const pressedAt = useRef(0);
  const deleteSure = useRef<Map<HTMLElement, ReturnType<typeof setTimeout>>>(new Map());

  const hold = () => {
    const asked = state.page?.id;
    return () => state.page?.id === asked;
  };

  useEffect(() => {
    const onClick = async (e: MouseEvent) => {
      const target = e.target as HTMLElement;
      const on = (q: string) => target.closest(q) as HTMLElement | null;
      if (!on("#now") && !on("#using")) using(false);

      const btn = on("button");
      switch (btn?.id) {
        case "start":
          return void startCall();
        case "settings":
          return void openSettings();
        case "setup-next": {
          const c = state.settings;
          if (!c) return;
          const g = (id: string) =>
            (document.getElementById(id) as HTMLInputElement | null)?.value ?? "";
          const keyEl = document.getElementById("SUMMARY_API_KEY") as HTMLInputElement | null;
          const locked = c.locked?.includes("SUMMARY_API_KEY");
          const key = keyEl && !locked ? keyEl.value : null;
          const values = {
            YOUR_NAME: g("YOUR_NAME"),
            SUMMARY_LANGUAGE: g("SUMMARY_LANGUAGE"),
            VOCABULARY: g("VOCABULARY"),
            SUMMARY_PROVIDER: g("SUMMARY_PROVIDER"),
            SUMMARY_URL: g("SUMMARY_URL"),
            SUMMARY_MODEL: g("SUMMARY_MODEL"),
            LANGUAGE: g("LANGUAGE"),
            SPEECH_DEVICE: g("SPEECH_DEVICE"),
            KEEP_AUDIO: g("KEEP_AUDIO"),
            DATA_DIR: g("DATA_DIR"),
          };
          if (state.setupStep < 2) {
            const a = await api("save_settings", toast, values, key);
            if (a) patch({ settings: a as SettingsJson, setupStep: state.setupStep + 1 });
          } else {
            const a = await api("save_settings", toast, values, key);
            if (a) patch({ settings: a as SettingsJson });
            patch({ view: "start" });
            await openStart();
          }
          return;
        }
        case "setup-skip":
          if (state.setupStep < 2) patch({ setupStep: state.setupStep + 1 });
          else {
            patch({ view: "start" });
            await openStart();
          }
          return;
        case "test-notes": {
          const a = await api("test_notes", toast);
          const out = document.getElementById("test-out");
          if (out && a) out.textContent = String(a.text ?? "");
          return;
        }
        case "show-older":
          await loadTasks(true);
          return;
        case "show-pass":
          patch({ fresh: new Set(state.passIds), pass: "" });
          redraw();
          return;
        case "blank": {
          const a = await api("new_page", toast);
          if (a?.page) openPage(a.page as PageJson);
          return;
        }
        case "back":
          return void openStart();
        case "mark":
          return void markNow();
        case "to-call":
          return void followCall();
        case "using":
          using(!document.getElementById("now"));
          return;
        case "end":
          return void endCall();
        case "undo":
          return void change("undo");
        case "copy": {
          const pageId = state.page?.id;
          if (pageId && (await api("copy", toast, pageId))) toast("Copied");
          return;
        }
        case "improve": {
          const pageId = state.page?.id;
          if (!pageId) return;
          const a = await api("improve", toast, pageId);
          if (a?.page) {
            setScrollPreserve();
            patch({ page: a.page as PageJson });
          }
          return;
        }
        case "delete": {
          const pageId = state.page?.id;
          if (!pageId || !btn) return;
          if (!btn.dataset.sure) {
            btn.dataset.sure = "1";
            btn.textContent = "Move to the recycle bin?";
            const t = setTimeout(() => {
              if (btn.isConnected) {
                delete btn.dataset.sure;
                btn.textContent = "Delete";
              }
            }, 4000);
            deleteSure.current.set(btn, t);
            return;
          }
          if (await api("delete", toast, pageId)) {
            toast("Moved to the Windows recycle bin");
            await openStart();
          }
          return;
        }
        case "add-note": {
          const el = document.getElementById("add-note");
          if (el)
            el.outerHTML = `<div class="it plain"><div><span class="tx" contenteditable="plaintext-only" data-edit="new-note" aria-label="New note" style="display:block;min-height:1.4em"></span></div></div>`;
          (
            document.querySelector("[data-edit=new-note]") as HTMLElement | null
          )?.focus();
          return;
        }
        case "cut": {
          if (state.node)
            return void change("remove_node", state.sel, state.node);
          return void change("remove_block", state.sel);
        }
      }

      const owed = on(".owed [data-task]")?.closest(".it") as HTMLElement | null;
      if (owed && on("[role=checkbox]")) {
        await api("tick", toast, owed.dataset.task, owed.dataset.n, true);
        await loadTasks();
        return;
      }

      const row = on("[data-open]");
      if (row?.dataset.open) {
        const a = await api("open", toast, row.dataset.open);
        if (a?.page) openPage(a.page as PageJson);
        return;
      }

      if (state.view !== "page" || !state.page) return;
      const mFold = on("[data-fold]");
      if (mFold) return void fold(!!mFold.dataset.fold);
      if (on("[data-copy]")) {
        const blk = on(".blk");
        const b = state.page.blocks.find((x) => x.id === blk?.dataset.b);
        if (b?.text && (await api("copy_text", toast, b.text))) toast("Copied");
        return;
      }
      if (on(".side [data-n]")) return void fold(false);
      if (!isLive() && state.page.state === "page" && on("main") && !on(".node")) {
        const b = on(".blk");
        pick(b ? b.dataset.b ?? null : null);
      }
    };

    document.addEventListener("click", onClick);
    return () => document.removeEventListener("click", onClick);
  }, [
    state,
    toast,
    patch,
    openStart,
    openSettings,
    openPage,
    startCall,
    markNow,
    followCall,
    endCall,
    change,
    fold,
    pick,
    isLive,
    loadTasks,
    using,
    redraw,
    setScrollPreserve,
  ]);

  useEffect(() => {
    const listen = async (how: "hold" | "click" = "hold") => {
      if (state.hearing || !canAsk()) return;
      patch({ hearing: how });
      spokenRef.current = api("listen", toast);
      if (!(await spokenRef.current)) patch({ hearing: "" });
    };

    const heard = async () => {
      if (!state.hearing) return;
      if (!(await spokenRef.current) || !state.hearing) return;
      patch({ hearing: "", busy: "Listening to what you said" });
      const isStill = hold();
      const a = await api("heard", toast);
      if (!isStill()) return;
      patch({ busy: "" });
      if (!a) return;
      if (!a.text) {
        toast("Nothing was heard. Try again, or type.");
        return;
      }
      const say = document.getElementById("say") as HTMLInputElement | null;
      if (say) {
        say.value = String(a.text);
        say.focus();
      }
    };

    const onKeyDown = (e: KeyboardEvent) => {
      const t = e.target as HTMLElement;
      if (e.key === "Escape" && document.getElementById("now")) {
        using(false);
        return document.getElementById("using")?.focus();
      }
      if (e.code === "Space" && e.ctrlKey && canAsk()) {
        e.preventDefault();
        if (!e.repeat) void listen();
        return;
      }
      if (t.isContentEditable) {
        if (e.key === "Escape") {
          const was = t.dataset.was ?? t.textContent;
          if (was != null) t.textContent = was;
          t.blur();
        }
        if (e.key === "Enter" && !(e.shiftKey && t.dataset.edit === "text")) {
          e.preventDefault();
          t.blur();
        }
        return;
      }
      if (t.id === "say") return;
      if (e.ctrlKey && e.key.toLowerCase() === "f") {
        e.preventDefault();
        return document.getElementById("find")?.focus();
      }
      if (e.ctrlKey && e.altKey && e.key.toLowerCase() === "m" && isLive()) {
        e.preventDefault();
        return void markNow();
      }
      if (e.ctrlKey && e.key === "1") return void fold(false);
      if (e.ctrlKey && e.key === "2" && state.page?.is_call) return void fold(true);
      if (state.view === "start") {
        if (e.key === "Enter" && !t.closest("button,select,input")) void startCall();
        return;
      }
      if (e.ctrlKey && e.key.toLowerCase() === "z" && !isLive()) {
        e.preventDefault();
        return void change("undo");
      }
      if (t.id === "talk" && (e.key === " " || e.key === "Enter")) {
        e.preventDefault();
        if (!e.repeat) {
          if (state.hearing) void heard();
          else void listen();
        }
        return;
      }
      if (e.key === "Escape" && state.adding != null) {
        patch({ adding: null });
        return;
      }
      if (t.id === "add") {
        if (e.key === "Enter") {
          e.preventDefault();
          return void addTyped((t as HTMLInputElement).value);
        }
        if (e.key === "Escape") {
          patch({ adding: null });
          return;
        }
        return;
      }
      if (
        state.view === "page" &&
        isLive() &&
        e.key.length === 1 &&
        !e.ctrlKey &&
        !e.metaKey &&
        !e.altKey
      ) {
        e.preventDefault();
        patch({ adding: e.key });
        requestAnimationFrame(() => {
          const el = document.getElementById("add") as HTMLInputElement | null;
          if (el) {
            el.focus();
            el.setSelectionRange(1, 1);
          }
        });
        return;
      }
      if (moveNotes(e)) return;
      if (e.key === "Tab" || t.closest("button,select,input")) return;
      if (e.key === "Escape") return void pick(null);
      if (t.matches(".blk") && e.key === "Enter")
        return void pick((t as HTMLElement).dataset.b ?? null);
      if (canAsk() && e.key.length === 1 && !e.ctrlKey && !e.metaKey && !e.altKey)
        document.getElementById("say")?.focus();
    };

    const moveNotes = (e: KeyboardEvent) => {
      const p = state.page;
      const notes = p?.notes;
      if (state.talk || !notes?.length) return false;
      if (e.key === "ArrowDown" || e.key === "ArrowUp") {
        e.preventDefault();
        const dir = e.key === "ArrowDown" ? 1 : -1;
        const noteAt = Math.max(
          0,
          Math.min(
            notes.length - 1,
            (state.noteAt < 0 ? 0 : state.noteAt) + dir,
          ),
        );
        patch({ noteAt });
        document
          .querySelector(`.it[data-n="${CSS.escape(notes[noteAt].id)}"]`)
          ?.scrollIntoView({ block: "nearest" });
        return true;
      }
      if (state.noteAt < 0) return false;
      const n = notes[state.noteAt];
      if (e.key === " " && n.content.kind === "task") {
        e.preventDefault();
        void change("tick", n.id, !n.content.done);
        return true;
      }
      if (e.key.toLowerCase() === "w") {
        e.preventDefault();
        patch({ openWhy: state.openWhy === n.id ? null : n.id });
        return true;
      }
      return false;
    };

    const onKeyUp = (e: KeyboardEvent) => {
      if (
        (e.code === "Space" || e.key === "Control") &&
        state.hearing === "hold"
      )
        void heard();
    };

    document.addEventListener("keydown", onKeyDown);
    document.addEventListener("keyup", onKeyUp);
    return () => {
      document.removeEventListener("keydown", onKeyDown);
      document.removeEventListener("keyup", onKeyUp);
    };
  }, [state, patch, canAsk, isLive, fold, markNow, startCall, change, pick, addTyped, toast]);

  useEffect(() => {
    const onPointerDown = (e: PointerEvent) => {
      if ((e.target as HTMLElement).closest("#talk")) {
        if (state.hearing) {
          void (async () => {
            if (!(await spokenRef.current) || !state.hearing) return;
            patch({ hearing: "", busy: "Listening to what you said" });
            const a = await api("heard", toast);
            patch({ busy: "" });
            if (a?.text) {
              const say = document.getElementById("say") as HTMLInputElement | null;
              if (say) {
                say.value = String(a.text);
                say.focus();
              }
            }
          })();
          return;
        }
        pressedAt.current = Date.now();
        patch({ hearing: "hold" });
        spokenRef.current = api("listen", toast);
        return;
      }
    };
    const onPointerUp = () => {
      if (state.hearing && pressedAt.current) {
        if (Date.now() - pressedAt.current > 400) {
          void (async () => {
            if (!(await spokenRef.current)) return;
            patch({ hearing: "", busy: "Listening to what you said" });
            const a = await api("heard", toast);
            patch({ busy: "" });
            if (a?.text) {
              const say = document.getElementById("say") as HTMLInputElement | null;
              if (say) {
                say.value = String(a.text);
                say.focus();
              }
            }
          })();
        } else patch({ hearing: "click" });
      }
      pressedAt.current = 0;
    };
    document.addEventListener("pointerdown", onPointerDown);
    document.addEventListener("pointerup", onPointerUp);
    return () => {
      document.removeEventListener("pointerdown", onPointerDown);
      document.removeEventListener("pointerup", onPointerUp);
    };
  }, [state.hearing, patch, toast]);

  useEffect(() => {
    const onChange = async (e: Event) => {
      const t = e.target as HTMLSelectElement;
      const part = t.id;
      if (!["app", "speaker", "microphone"].includes(part)) return;
      const a = await api("choose", toast, part, t.value);
      if (a) patch({ start: a as typeof state.start });
      else await loadStart();
      if (state.call && isLive()) {
        patch({
          call: state.call
            ? { ...state.call, app: state.start?.app || "all sound" }
            : null,
        });
        using(true);
      }
      document.getElementById(part)?.focus();
    };
    document.addEventListener("change", onChange);
    return () => document.removeEventListener("change", onChange);
  }, [state, patch, toast, loadStart, isLive, using]);

  useEffect(() => {
    const onFocusIn = (e: FocusEvent) => {
      const t = e.target as HTMLElement;
      if (t.isContentEditable) t.dataset.was = t.textContent ?? "";
    };
    const onFocusOut = async (e: FocusEvent) => {
      const t = e.target as HTMLElement;
      const kind = t.dataset?.edit;
      if (!kind || (!t.isConnected && kind !== "text")) return;
      const text = (
        kind === "text" ? (t as HTMLElement).innerText : t.textContent ?? ""
      ).trim();
      const was = (t.dataset.was ?? "").trim();
      if (text === was) {
        if (kind === "new-note") redraw();
        return waitingPage();
      }
      await new Promise((done) => setTimeout(done, 160));
      const note = t.closest("[data-n]")?.getAttribute("data-n");
      switch (kind) {
        case "title":
          return void change("rename", text);
        case "them":
          return void change("rename_other", text);
        case "note":
          if (note) return void change("rewrite", note, text);
          return;
        case "deadline":
          if (note) return void change("set_deadline", note, text);
          return;
        case "new-note":
          return void change("add_note", text);
        case "text": {
          const b = t.closest(".blk")?.getAttribute("data-b");
          if (!b) return;
          return text
            ? void change("write_text", b, text)
            : void change("remove_block", b);
        }
      }
    };

    const waitingPage = () => {
      if (state.waiting && state.waiting.id === state.page?.id && !state.busy) {
        patch({ page: state.waiting, waiting: null });
        redraw();
      } else patch({ waiting: null });
    };

    document.addEventListener("focusin", onFocusIn);
    document.addEventListener("focusout", onFocusOut);
    return () => {
      document.removeEventListener("focusin", onFocusIn);
      document.removeEventListener("focusout", onFocusOut);
    };
  }, [state, change, redraw, patch]);
}