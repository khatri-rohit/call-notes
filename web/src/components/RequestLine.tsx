import {
  choosePart,
  chosenBlock,
  finishListening,
  isListening,
  listen,
  pressSpeak,
  removeChosen,
  scopeNow,
  sendLine,
  setDraft,
  stopLine,
} from "../actions/line";
import { openNotes, openPage, useAppState, type Composer } from "../state";

const HOW_TO_END = {
  hold: "Let go when you are done",
  click: "Press again when you are done",
};

/** The line that takes requests, for one note or for several. */
export function RequestLine({ now }: { now: Composer }) {
  const { line, draft } = now;
  return (
    <>
      {line.kind === "ready" || line.kind === "listening" ? (
        <Speak isListening={line.kind === "listening"} />
      ) : (
        <Waiting
          doing={line.kind === "asking" ? "Working on it" : "Writing what you said"}
          text={line.kind === "asking" ? line.text : draft}
        />
      )}
      {line.kind === "listening" && (
        <div className="hear" aria-live="polite">
          {draft ? `${draft} …` : HOW_TO_END[line.end]}
        </div>
      )}
      {line.kind === "ready" && <Request draft={draft} />}
    </>
  );
}

/** Pressing begins and ends listening. Letting go is noticed everywhere, see App. */
const Speak = ({ isListening: isOn }: { isListening: boolean }) => (
  <button
    id="talk"
    className={isOn ? "rec" : ""}
    title="Hold it, or click to start and to finish. Then Enter to send. Or hold Ctrl + Space"
    onPointerDown={pressSpeak}
    onKeyDown={(event) => {
      if ((event.key !== "Enter" && event.key !== " ") || event.repeat) return;
      event.preventDefault();
      void (isListening() ? finishListening() : listen());
    }}
  >
    {isOn ? "Listening" : "Speak"}
  </button>
);

const Waiting = ({ doing, text }: { doing: string; text: string }) => (
  <>
    <span className="state">{doing}</span>
    <span className="busy">{text}</span>
    <button onClick={stopLine}>Stop</button>
  </>
);

function Request({ draft }: { draft: string }) {
  const { many } = useAppState();
  const scope = scopeNow();
  const open = scope === "note" ? openPage() : null;
  const block = open && chosenBlock(open);
  const count = many.chosen.length;
  const hint = {
    note: noteHint(block && (block.title || "this text")),
    several:
      many.way === "each"
        ? `Ask ${count} ${count === 1 ? "note" : "notes"} at once`
        : `Ask a question about ${count} ${count === 1 ? "note" : "notes"}`,
    all: "Ask all your notes a question",
  }[scope];
  return (
    <>
      <input
        id="say"
        autoComplete="off"
        aria-label="Ask for something, or write"
        placeholder={hint}
        value={draft}
        onChange={({ currentTarget }) => setDraft(currentTarget.value)}
        onKeyDown={(event) => {
          if (event.key === "Enter") void sendLine();
          if (event.key === "Escape") {
            event.currentTarget.blur();
            choosePart(null);
          }
        }}
      />
      {open?.page.is_improving && (
        <span className="state">{open.progress || "Improving from the full recording"}</span>
      )}
      <button id="send" onClick={() => void sendLine()}>
        Enter
      </button>
      {block && <button onClick={() => void removeChosen()}>Remove</button>}
    </>
  );
}

function noteHint(chosen: string | null) {
  const page = openNotes();
  if (!page) return "";
  if (chosen) return `Change ${chosen.toLowerCase()}`;
  if (page.mode === "personal") return "Ask for an explanation, or say: add this to learning";
  return page.is_call
    ? "Ask for a message, a diagram, anything"
    : "Write, or ask for a table or a diagram";
}
