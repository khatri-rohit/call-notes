import { followCall } from "./actions/call";
import { composer } from "./actions/line";
import { refreshPage, showNewNotes, showPage } from "./actions/page";
import { loadPages, loadStart } from "./actions/start";
import { putTab } from "./actions/go";
import type { NotesPage, PythonEvent, Utterance } from "./contract";
import { keepAtEnd } from "./lib/scroll";
import {
  current,
  findTab,
  openPage,
  update,
  updateCall,
  updatePage,
  type Finished,
} from "./state";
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
      return showFailure(event);
    case "work":
      return update({ work: event.work });
    case "progress":
      return updatePage(() => ({ progress: event.text }), event.id);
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
  const page = findTab(current().call?.id ?? null)?.page;
  if (page?.state === "page" && page.is_live)
    updatePage(() => ({ page: { ...page, ...change(page) } }), page.id);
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

const MOST_FINISHED = 5;

/** Keep what ended for the list in the line, the newest first. */
function remember(ended: Finished) {
  const others = current().finished.filter(({ id }) => id !== ended.id);
  update({ finished: [ended, ...others].slice(0, MOST_FINISHED) });
}

const isShown = (id: string) => openPage()?.page.id === id;

function showAnswer(event: EventOf<"asked">) {
  const { page, id } = event;
  if (event.is_question) return showQuestionAnswer(event);
  const tab = findTab(id);
  const line = tab?.line;
  remember({ id, heading: page.heading, text: "Changed", isProblem: false });
  if (!isShown(id)) notify(`${page.heading} is ready`);
  if (line?.kind !== "asking") return refreshPage(page);
  // A request changes either a block or notes.
  if (!event.changed && isShown(id)) notify("Notes changed", 6000, { page: id });
  const changed = event.changed ? { id: event.changed, old: line.target } : null;
  updatePage(
    ({ selection, draft }) => ({
      page,
      line: { kind: "ready" },
      // Something else can be typed there, if this was asked from another note.
      draft: draft.trim() === line.text ? "" : draft,
      isConversation: false,
      isNews: !isShown(id),
      selection: line.target ? selection : null,
      changed,
      fresh: new Set(event.notes),
    }),
    id,
  );
}

/** Open the page with the answer, unless the user is busy with something else by now. */
function showQuestionAnswer({ id, page }: EventOf<"asked">) {
  const isWaiting = composer() === current().many;
  update({ many: { ...current().many, line: { kind: "ready" }, draft: "" } });
  remember({ id, heading: page.heading, text: "Answered", isProblem: false });
  if (isWaiting) {
    update({ scope: "note" });
    return showPage(page);
  }
  putTab(page);
  updatePage(() => ({ isNews: true }), id);
  notify("Your answer is ready");
}

/** Give the words back to the line that asked, so that they can be tried again. */
function showFailure({ id, is_question, heading, error }: EventOf<"ask_failed">) {
  const { many } = current();
  if (is_question) update({ many: { ...many, line: { kind: "ready" } } });
  else updatePage(() => ({ line: { kind: "ready" } }), id);
  if (!is_question) remember({ id, heading, text: error, isProblem: true });
  notify(is_question || isShown(id) ? error : `${heading}: ${error}`, 7000);
}

function showImproved(event: EventOf<"improved">) {
  if (event.problem) notifyAlso(event.problem);
  if (current().view?.kind === "start") void loadPages();
  if (!event.page) return;
  const { id, page, problem, summary, changed } = event;
  const text = problem || summary || "Notes made again";
  remember({ id, heading: page.heading, text, isProblem: !!problem });
  refreshPage(page);
  if (!isShown(id)) updatePage(() => ({ isNews: true }), id);
  if (summary) updatePage(() => ({ pass: { summary, notes: changed } }), id);
}
