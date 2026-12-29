import { useRef } from "react";
import { useApp } from "../context/AppContext";
import { READY, chosenLabel, type LineState } from "../context/state";
import { api } from "../lib/api";

const LONG_PRESS_MS = 400;

/** Speaking into the line, by holding Speak or Ctrl + Space, or by clicking twice. */
export function useSpeaking() {
  const { state, patch, canAsk, toast } = useApp();
  // Always the newest state. Letting go of two keys at once ends listening only once.
  const now = useRef(state);
  now.current = state;
  const pressedAt = useRef(0);

  const go = (line: LineState, draft = now.current.draft) => {
    now.current = { ...now.current, line, draft };
    patch({ line, draft });
  };
  const isStarted = (started: Promise<boolean>) => {
    const { line } = now.current;
    return line.kind === "listening" && line.started === started;
  };

  const listen = async () => {
    if (!canAsk()) return;
    const started = api("listen", toast).then((answer) => answer !== null);
    go({ kind: "listening", end: "hold", started });
    if (!(await started) && isStarted(started)) go(READY);
  };

  const heard = async () => {
    const { line } = now.current;
    if (line.kind !== "listening") return;
    if (!(await line.started) || !isStarted(line.started)) return;
    const transcribing: LineState = { kind: "transcribing" };
    go(transcribing);
    const { draft } = now.current;
    // The name of a box is replaced, unless you changed it already.
    const before = draft === chosenLabel(now.current) ? "" : draft;
    const answer = await api("heard", toast, before);
    if (now.current.line !== transcribing) return; // stopped, or another page is open
    const text = typeof answer?.text === "string" ? answer.text : "";
    go(READY, text || draft);
    if (answer && !text) toast("Nothing was heard. Try again, or type.");
    if (text) setTimeout(focusEnd);
  };

  /** Speak was pressed. */
  const press = () => {
    if (now.current.line.kind === "listening") return void heard();
    pressedAt.current = Date.now();
    void listen();
  };

  /** Speak was let go. A long press ends here, a short one listens until the next. */
  const release = () => {
    const { line } = now.current;
    if (line.kind === "listening" && pressedAt.current) {
      if (Date.now() - pressedAt.current > LONG_PRESS_MS) void heard();
      else go({ ...line, end: "click" });
    }
    pressedAt.current = 0;
  };

  return { listen, heard, press, release };
}

/** Put the caret behind the last word, and show it. */
function focusEnd() {
  const say = document.getElementById("say");
  if (!(say instanceof HTMLInputElement)) return;
  say.focus();
  say.setSelectionRange(say.value.length, say.value.length);
  say.scrollLeft = say.scrollWidth;
}
