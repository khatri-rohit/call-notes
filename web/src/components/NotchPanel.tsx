import { useEffect, useState } from "react";
import { followCall } from "../actions/call";
import { scopeNow, setScope, stopWork, toggleChosen, updateMany } from "../actions/line";
import { openPageById } from "../actions/start";
import type { ListedPage, PageId, RunningWork } from "../contract";
import { ask } from "../python";
import { nameOf, openNotes, update, useAppState, type Scope } from "../state";

const MOST_LISTED = 40;
const DOING: Record<RunningWork["kind"], string> = {
  call: "Recording",
  request: "Working on",
  question: "Looking for",
  improving: "Making the notes",
};

/** Opens above or below the line: which notes a request is for, and what runs. */
export function NotchPanel({ canChoose }: { canChoose: boolean }) {
  useEffect(() => {
    const onDown = ({ target }: Event) => {
      if (target instanceof Element && !target.closest("#line")) update({ isNotchOpen: false });
    };
    document.addEventListener("pointerdown", onDown);
    return () => document.removeEventListener("pointerdown", onDown);
  }, []);
  return (
    <div className="panel" role="region" aria-label="Notes and running work">
      {canChoose && <Choose />}
      <Running />
      <JustFinished />
    </div>
  );
}

function Segments<Value extends string>({
  label,
  value,
  options,
  onChoose,
}: {
  label: string;
  value: Value;
  options: [Value, string][];
  onChoose: (value: Value) => void;
}) {
  return (
    <div className="fold" role="group" aria-label={label}>
      {options.map(([option, name]) => (
        <button key={option} aria-pressed={option === value} onClick={() => onChoose(option)}>
          {name}
        </button>
      ))}
    </div>
  );
}

function Choose() {
  const { many, start } = useAppState();
  const scope = scopeNow();
  const scopes: [Scope, string][] = [
    ["several", "Several"],
    ["all", "All notes"],
  ];
  if (openNotes()) scopes.unshift(["note", "This note"]);
  return (
    <>
      <Segments label="Ask" value={scope} options={scopes} onChoose={setScope} />
      {scope === "several" && (
        <>
          <PickNotes />
          <Segments
            label="What to do with them"
            value={many.way}
            options={[
              ["each", "Change each one"],
              ["one", "One answer from all"],
            ]}
            onChoose={(way) => updateMany({ way })}
          />
        </>
      )}
      <p className="soft">
        {scope === "note" && "Your request changes only the note that is open."}
        {scope === "several" &&
          (many.way === "each"
            ? "Every chosen note gets its own answer, and you can undo each one."
            : "The answer is a new page that shows where it comes from.")}
        {scope === "all" &&
          "Finds the notes that fit your question. The answer is a new page that shows where it comes from."}
        {scope !== "note" &&
          start?.is_cloud &&
          " The words of these notes go to your notes model."}
      </p>
    </>
  );
}

/** The open notes first, and then the newest others. */
function PickNotes() {
  const { tabs, many } = useAppState();
  const [listed, setListed] = useState<ListedPage[]>([]);
  useEffect(() => {
    void ask("pages", "").then((found) => found && setListed(found.pages));
  }, []);
  const open = tabs.flatMap(({ page }) =>
    page.state === "page" && !page.is_live ? [{ id: page.id, name: nameOf(page) }] : [],
  );
  const others = listed
    .filter(({ id }) => !tabs.some(({ page }) => page.id === id))
    .map(({ id, heading, day }) => ({ id, name: heading, day }));
  const notes: { id: PageId; name: string; day?: string }[] = [...open, ...others];
  return (
    <ul className="pick" aria-label="Notes to ask">
      {notes.slice(0, MOST_LISTED).map(({ id, name, day }) => (
        <li key={id}>
          <button
            role="checkbox"
            aria-checked={many.chosen.includes(id)}
            onClick={() => toggleChosen(id)}
          >
            <i className="tick" />
            <span>{name}</span>
            <span className="soft">{day ?? "Open"}</span>
          </button>
        </li>
      ))}
      {!notes.length && <li className="soft">There are no notes yet.</li>}
    </ul>
  );
}

function Running() {
  const { work, mode } = useAppState();
  return (
    <>
      <h2>Running now</h2>
      {!work.length && <p className="soft">Nothing is running.</p>}
      <ul className="work">
        {work.map(({ id, kind, heading, text, mode: its }) => (
          <li key={`${kind} ${id}`}>
            <i className={kind === "call" ? "rec" : "busy-dot"} />
            <div>
              <b>{heading}</b>
              <span className="soft">
                {DOING[kind]}
                {(kind === "request" || kind === "question") && `: ${text}`}
                {its !== mode && (its === "work" ? ", in Work" : ", in Personal")}
              </span>
            </div>
            {its === mode && kind !== "question" && (
              <button
                aria-label={`Open ${heading}`}
                onClick={() => void (kind === "call" ? followCall() : openPageById(id))}
              >
                Open
              </button>
            )}
            {(kind === "request" || kind === "question") && (
              <button aria-label={`Stop ${heading}`} onClick={() => stopWork(id)}>
                Stop
              </button>
            )}
          </li>
        ))}
      </ul>
    </>
  );
}

function JustFinished() {
  const { finished } = useAppState();
  if (!finished.length) return null;
  return (
    <>
      <h2>Just finished</h2>
      <ul className="work">
        {finished.map(({ id, heading, text, isProblem }) => (
          <li key={id}>
            <i className={isProblem ? "failed" : "tick on"} />
            <div>
              <b>{heading}</b>
              <span className="soft">{text}</span>
            </div>
            <button aria-label={`Open ${heading}`} onClick={() => void openPageById(id)}>
              Open
            </button>
          </li>
        ))}
      </ul>
    </>
  );
}
