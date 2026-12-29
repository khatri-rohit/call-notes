import { followCall } from "./actions/call";
import { refreshPage, showNewNotes } from "./actions/page";
import { loadPages, loadStart } from "./actions/start";
import type { NotesPage, PythonEvent, Utterance } from "./contract";
import { keepAtEnd } from "./lib/scroll";
import { current, openNotes, openPage, updateCall, updatePage } from "./state";
import { notify, notifyAlso } from "./toast";

const CAPTION_MS = 6000;
const TROUBLE_MS = 9000;

let captionTimer: ReturnType<typeof setTimeout>;
let troubleTimer: ReturnType<typeof setTimeout>;

/** Show what Python reports by itself. */
export function receive(event: PythonEvent) {
  switch (event.type) {
    case "line":
      showCaption(event.line);
      return addLine(event.line);
    case "hearing":
      return showCaption(event);
    case "notes":
      return showNewNotes(event.page, event.new);
    case "status":
      return updateCall({ delay: event.reason });
    case "trouble":
      return showTrouble(event.text, event.is_lasting);
    case "switched":
      changeLive((page) => ({
        changes: [...page.changes, { at: callSeconds(), text: event.text }],
      }));
      showTrouble(event.text.startsWith("Unplugged") ? event.text : "", false);
      return void loadStart();
    case "stage":
      return updateCall({ stage: event.text });
    case "call":
      return void followCall(event.problem);
    case "asked":
      return showAnswer(event);
    case "ask_failed":
      updatePage(() => ({ line: { kind: "ready" } }));
      return notify(event.error, 7000);
    case "progress":
      return updatePage(({ page }) => (page.id === event.id ? { progress: event.text } : {}));
    case "improved":
      return showImproved(event);
    case "problem":
      return notify(event.text, 9000);
  }
}

/** How long the call is recorded, in seconds. */
export function callSeconds() {
  const { call } = current();
  return call ? (Date.now() - call.begunAt) / 1000 : 0;
}

type EventOf<Type extends PythonEvent["type"]> = Extract<PythonEvent, { type: Type }>;

function showCaption({ speaker, text }: Pick<Utterance, "speaker" | "text">) {
  updateCall({ caption: { speaker, text }, stage: "" });
  clearTimeout(captionTimer);
  captionTimer = setTimeout(() => updateCall({ caption: null }), CAPTION_MS);
}

function showTrouble(trouble: string, isLasting: boolean) {
  updateCall({ trouble });
  clearTimeout(troubleTimer);
  if (!isLasting) troubleTimer = setTimeout(() => updateCall({ trouble: "" }), TROUBLE_MS);
}

/** Change the page of the running call, if it is the one that is open. */
function changeLive(change: (page: NotesPage) => Partial<NotesPage>) {
  const page = openNotes();
  if (page?.is_live) updatePage(() => ({ page: { ...page, ...change(page) } }));
}

function addLine(line: Utterance) {
  keepAtEnd(() =>
    changeLive(({ lines }) => {
      // New notes bring all lines along, so this one can be there already.
      const isKnown = lines.some(
        ({ start, speaker, text }) =>
          start === line.start && speaker === line.speaker && text === line.text,
      );
      return isKnown ? {} : { lines: [...lines, line].sort((a, b) => a.start - b.start) };
    }),
  );
}

function showAnswer(event: EventOf<"asked">) {
  const line = openPage()?.line;
  if (line?.kind !== "asking") return;
  const changed = event.changed ? { id: event.changed, old: line.target } : null;
  updatePage(({ selection }) => ({
    page: event.page,
    line: { kind: "ready" },
    draft: "",
    isConversation: false,
    selection: line.target ? selection : null,
    changed,
  }));
}

function showImproved(event: EventOf<"improved">) {
  if (event.problem) notifyAlso(event.problem);
  if (current().view?.kind === "start") return void loadPages();
  if (!event.page || openPage()?.page.id !== event.id) return;
  refreshPage(event.page);
  if (event.summary)
    updatePage(() => ({ pass: { summary: event.summary, notes: event.changed } }));
}
