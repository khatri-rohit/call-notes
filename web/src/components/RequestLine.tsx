import {
  choosePart,
  chosenBlock,
  finishListening,
  isListening,
  listen,
  pressSpeak,
  removeChosen,
  sendLine,
  stopLine,
} from "../actions/line";
import type { NotesPage } from "../contract";
import { updatePage, type OpenPage } from "../state";

const HOW_TO_END = {
  hold: "Let go when you are done",
  click: "Press again when you are done",
};

/** The line at the bottom of a page, which takes requests. */
export function RequestLine({ open, page }: { open: OpenPage; page: NotesPage }) {
  const { line, draft } = open;
  return (
    <div className="wrap">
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
      {line.kind === "ready" && <Request open={open} page={page} />}
    </div>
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

function Request({ open, page }: { open: OpenPage; page: NotesPage }) {
  const block = chosenBlock(open);
  return (
    <>
      <input
        id="say"
        autoComplete="off"
        aria-label="Ask for something, or write"
        placeholder={hint(block && (block.title || "this text"), page)}
        value={open.draft}
        onChange={({ currentTarget }) => updatePage(() => ({ draft: currentTarget.value }))}
        onKeyDown={(event) => {
          if (event.key === "Enter") void sendLine();
          if (event.key === "Escape") {
            event.currentTarget.blur();
            choosePart(null);
          }
        }}
      />
      <button onClick={() => void sendLine()}>Enter</button>
      <span className="state">
        {page.is_improving && (open.progress || "Improving from the full recording")}
      </span>
      {block && <button onClick={() => void removeChosen()}>Remove</button>}
    </>
  );
}

function hint(chosen: string | null, page: NotesPage) {
  if (chosen) return `Change ${chosen.toLowerCase()}`;
  if (page.mode === "personal") return "Ask for an explanation, a study plan, a diagram";
  return page.is_call
    ? "Ask for a message, a diagram, anything"
    : "Write, or ask for a table or a diagram";
}
