import { useEffect, useState } from "react";
import { mmss, useApp } from "../context/AppContext";
import { api } from "../lib/api";
import { esc } from "../lib/utils";
import { UsingPanel } from "./StartSentence";

const HOW_TO_END = {
  hold: "Let go when you are done",
  click: "Press again when you are done",
};

export function FooterLine() {
  const {
    state,
    isLive,
    elapsed,
    captionNow,
    markNow,
    endCall,
    using,
    addTyped,
    patch,
    canAsk,
    change,
    toast,
    pick,
  } = useApp();
  const [tick, setTick] = useState(0);
  const p = state.page;

  useEffect(() => {
    if (!isLive()) return;
    const iv = setInterval(() => setTick((t) => t + 1), 500);
    return () => clearInterval(iv);
  }, [isLive]);

  void tick;

  const hidden =
    state.view !== "page" || !p || p.state !== "page";

  if (hidden) return <footer id="line" hidden />;

  if (isLive() && state.call) {
    const cap = captionNow();
    return (
      <footer id="line">
        {state.usingOpen && state.start ? (
          <UsingPanel start={state.start} trouble={state.trouble} />
        ) : null}
        <div className="wrap">
          <button
            type="button"
            id="using"
            aria-expanded={state.usingOpen}
            aria-label={`Recording ${state.call.app}. Change`}
            onClick={() => using(!state.usingOpen)}
          >
            <span className="rec">{mmss(elapsed())}</span>
            <u>{esc(state.call.app)}</u>
          </button>
          <div
            className={`cap${cap.isProblem || cap.text.length < 40 ? " fit" : ""}`}
            aria-live="off"
          >
            <span className={cap.isProblem ? "bad" : ""}>{cap.text}</span>
          </div>
          {state.adding != null ? (
            <input
              id="add"
              autoComplete="off"
              aria-label="Your note"
              defaultValue={state.adding}
              onKeyDown={(e) => {
                if (e.key === "Enter") {
                  e.preventDefault();
                  void addTyped(e.currentTarget.value);
                }
                if (e.key === "Escape") {
                  patch({ adding: null });
                }
              }}
            />
          ) : null}
          <button
            type="button"
            id="mark"
            className={state.markFlash ? "on" : ""}
            onClick={() => void markNow()}
          >
            Mark
          </button>
          <button type="button" id="end" onClick={() => void endCall()}>
            End call
          </button>
        </div>
      </footer>
    );
  }

  if (state.hearing) {
    return (
      <footer id="line">
        <div className="wrap">
          <button type="button" id="talk" className="rec">
            Listening
          </button>
          <div className="hear" aria-live="polite">
            {HOW_TO_END[state.hearing]}
          </div>
        </div>
      </footer>
    );
  }

  if (state.busy) {
    return (
      <footer id="line">
        <div className="wrap">
          <span className="state">Working on it</span>
          <span className="busy">{esc(state.busy)}</span>
          <button
            type="button"
            id="stop"
            onClick={() => {
              const text = state.busy;
              patch({ busy: "" });
              void api("stop_ask", toast);
              const say = document.getElementById("say") as HTMLInputElement | null;
              if (say) say.value = text;
            }}
          >
            Stop
          </button>
        </div>
      </footer>
    );
  }

  const b = p.blocks.find((x) => x.id === state.sel);
  const n = b?.nodes?.find((node) => node.id === state.node);
  const hint = b
    ? `Change ${b.title ? b.title.toLowerCase() : "this text"}`
    : p.is_call
      ? "Ask for a message, a diagram, anything"
      : "Write, or ask for a table or a diagram";

  return (
    <footer id="line">
      <div className="wrap">
        <button type="button" id="talk" title="Hold it, or click to start and to finish. Then Enter to send. Or hold Ctrl + Space">
          Speak
        </button>
        <input
          id="say"
          autoComplete="off"
          defaultValue={n?.label ?? ""}
          aria-label="Ask for something, or write"
          placeholder={hint}
          onKeyDown={(e) => {
            if (e.key === "Enter") {
              e.preventDefault();
              void askLine(e.currentTarget.value);
            }
            if (e.key === "Escape") {
              e.currentTarget.blur();
              pick(null);
            }
          }}
        />
        <button
          type="button"
          id="send"
          onClick={() => {
            const say = document.getElementById("say") as HTMLInputElement | null;
            if (say) void askLine(say.value);
          }}
        >
          Enter
        </button>
        <span className="state">
          {p.is_improving ? p.progress || "Improving from the full recording" : ""}
        </span>
        {b ? (
          <button type="button" id="cut">
            Remove
          </button>
        ) : null}
      </div>
    </footer>
  );

  async function askLine(text: string) {
    const page = state.page;
    if (!page) return;
    text = text.trim();
    if (!text || !canAsk()) return;
    if (state.node && state.sel)
      return void change("rename_node", state.sel, state.node, text);
    patch({
      busy: text,
      askTarget: state.sel,
      askOld: b ?? null,
    });
    const started = await api("ask", toast, page.id, text, state.sel);
    if (!started) {
      patch({ busy: "", askTarget: null, askOld: null });
      const say = document.getElementById("say") as HTMLInputElement | null;
      if (say) say.value = text;
    }
  }
}