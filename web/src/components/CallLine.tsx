import { useEffect, useLayoutEffect, useRef, useState } from "react";
import { endCall, markLine, saveTyped } from "../actions/call";
import { callSeconds } from "../events";
import { clockTime } from "../lib/utils";
import { updateCall, useAppState, type Call } from "../state";
import { StartSentence } from "./StartSentence";

/** The line at the bottom while a call is recorded. */
export function CallLine({ call, them }: { call: Call; them: string }) {
  const { mode } = useAppState();
  return (
    <>
      {call.isPanelOpen && <Panel trouble={call.trouble} />}
      <div className="wrap">
        <button
          id="using"
          aria-expanded={call.isPanelOpen}
          aria-label={`Recording ${call.app}. Change`}
          onClick={() => updateCall({ isPanelOpen: !call.isPanelOpen })}
        >
          <Clock />
          <u>{call.app}</u>
        </button>
        <Caption {...captionOf(call, them)} />
        {call.typed !== null && <TypedNote first={call.typed} />}
        <button id="mark" className={call.isMarked ? "on" : ""} onClick={() => void markLine()}>
          Mark
        </button>
        <button id="end" disabled={call.isEnding} onClick={() => void endCall()}>
          {mode === "personal" ? "End lesson" : "End call"}
        </button>
      </div>
    </>
  );
}

/** Choose what the line says: a problem first, then what is said now. */
function captionOf(call: Call, them: string) {
  const problem = call.trouble || call.delay;
  if (problem) return { text: problem, isProblem: true };
  if (!call.caption) return { text: call.stage || "Listening", isProblem: false };
  const { speaker, text } = call.caption;
  return { text: `${speaker === "Me" ? "Me" : them}: ${text}`, isProblem: false };
}

/** What is said now, or a problem. Of a long sentence the end is shown. */
function Caption({ text, isProblem }: { text: string; isProblem: boolean }) {
  const box = useRef<HTMLDivElement>(null);
  const words = useRef<HTMLSpanElement>(null);
  const [isShort, setIsShort] = useState(true);
  useLayoutEffect(() => {
    if (box.current && words.current)
      setIsShort(words.current.offsetWidth <= box.current.clientWidth);
  }, [text]);
  return (
    <div ref={box} className={isProblem || isShort ? "cap fit" : "cap"}>
      <span ref={words} className={isProblem ? "bad" : ""}>
        {text}
      </span>
    </div>
  );
}

/** How long the call is recorded. It counts by itself, so nothing else is drawn again. */
function Clock() {
  const [seconds, setSeconds] = useState(callSeconds);
  useEffect(() => {
    const timer = setInterval(() => setSeconds(callSeconds()), 500);
    return () => clearInterval(timer);
  }, []);
  return <span className="rec">{clockTime(seconds)}</span>;
}

/** A note that is typed during the call. It begins with the key that opened it. */
function TypedNote({ first }: { first: string }) {
  return (
    <input
      id="add"
      autoComplete="off"
      autoFocus
      aria-label="Your note"
      defaultValue={first}
      onFocus={({ currentTarget }) =>
        currentTarget.setSelectionRange(first.length, first.length)
      }
      onKeyDown={(event) => {
        if (event.key === "Enter") void saveTyped(event.currentTarget.value);
        if (event.key === "Escape") updateCall({ typed: null });
      }}
    />
  );
}

/** Change what is recorded without leaving the call. A click beside it closes it. */
function Panel({ trouble }: { trouble: string }) {
  const { start } = useAppState();
  useEffect(() => {
    const onClick = ({ target }: MouseEvent) => {
      if (target instanceof Element && !target.closest("#now,#using"))
        updateCall({ isPanelOpen: false });
    };
    document.addEventListener("click", onClick);
    return () => document.removeEventListener("click", onClick);
  }, []);
  return (
    <div id="now">
      <div className="wrap">
        {start && <StartSentence prefix="Recording" start={start} />}
        <p className="soft">
          {trouble || "Changes apply at once, and the call keeps recording."}
        </p>
      </div>
    </div>
  );
}
