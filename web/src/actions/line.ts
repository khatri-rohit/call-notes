import type { BlockId, PageId } from "../contract";
import { ask } from "../python";
import {
  current,
  findTab,
  openNotes,
  openPage,
  update,
  updatePage,
  type Composer,
  type LineState,
  type Many,
  type OpenPage,
  type Scope,
} from "../state";
import { notify } from "../toast";
import { changePage, sayRemoved } from "./page";

const READY: LineState = { kind: "ready" };
const LONG_PRESS_MS = 400;

// --- what the line is about

/** What the line is about now. Without an open note it can only be about several. */
export function scopeNow(): Scope {
  const { call, scope } = current();
  if (openNotes() && (scope === "note" || call)) return "note";
  return scope === "note" ? "all" : scope;
}

/** The notes that the line is about, or null where it takes no requests. */
export function composer(): Composer | null {
  const { view, call, many } = current();
  if (openNotes()?.is_live) return null;
  if (openNotes() && scopeNow() === "note") return openPage();
  return !call && (view?.kind === "start" || view?.kind === "page") ? many : null;
}

function updateComposer(change: Partial<Composer>) {
  if (composer() === current().many) updateMany(change);
  else updatePage(() => change);
}

export function updateMany(change: Partial<Many>) {
  update({ many: { ...current().many, ...change } });
}

export const setDraft = (draft: string) => updateComposer({ draft });

/** Talk to one note, to several or to all of them. Several begins with the open note. */
export function setScope(scope: Scope) {
  const id = openNotes()?.id;
  const { chosen } = current().many;
  if (scope === "several" && !chosen.length && id) updateMany({ chosen: [id] });
  update({ scope });
}

export function toggleChosen(id: PageId) {
  const { chosen } = current().many;
  updateMany({
    chosen: chosen.includes(id) ? chosen.filter((other) => other !== id) : [...chosen, id],
  });
}

/** Whether the line takes a request now. */
export const canAsk = () => composer()?.line.kind === "ready";

// --- choosing a part of the note

export function chosenBlock({ page, selection }: OpenPage) {
  if (page.state !== "page") return null;
  return page.blocks.find((block) => block.id === selection?.block) ?? null;
}

function chosenLabel(open: OpenPage) {
  const block = chosenBlock(open);
  if (block?.kind !== "diagram") return undefined;
  return block.nodes.find((node) => node.id === open.selection?.node)?.label;
}

/** Choose a block or a box. The name of a box comes into the line, to be changed there. A
 * request that is typed already stays when the user points at a block. */
export function choosePart(block: BlockId | null, node: string | null = null) {
  if (block !== null) update({ scope: "note" }); // a part belongs to this note alone
  updatePage((open) => {
    const selection = block === null ? null : { block, node };
    const label = chosenLabel({ ...open, selection });
    return { selection, draft: label ?? (open.selection?.node ? "" : open.draft) };
  });
}

export async function removeChosen() {
  const selection = openPage()?.selection;
  const isRemoved = selection?.node
    ? await changePage("remove_node", selection.block, selection.node)
    : await changePage("remove_block", selection?.block);
  if (isRemoved) sayRemoved();
}

// --- asking

/** Send what is in the line. */
export async function sendLine() {
  const now = composer();
  const text = now?.draft.trim();
  if (!now || !text || !canAsk()) return;
  if (now !== current().many) return askThis(openPage()!, text);
  const { chosen, way } = current().many;
  if (scopeNow() === "all") return askTogether(text, null);
  if (!chosen.length) return notify("Choose at least one note.");
  return way === "one" ? askTogether(text, chosen) : askEach(text, chosen);
}

/** Send a new name for the chosen box, or a request about the open note. */
async function askThis(open: OpenPage, text: string) {
  const { selection, page } = open;
  if (selection?.node) {
    await changePage("rename_node", selection.block, selection.node, text);
    return;
  }
  // The draft stays until the answer is there, in case it has to be tried again.
  const asking: LineState = { kind: "asking", text, target: chosenBlock(open) };
  updatePage(() => ({ line: asking }));
  if (!(await ask("ask", page.id, text, selection?.block ?? null))) finish(asking);
}

/** Ask every chosen note for the same thing. Each one works on its own. */
async function askEach(text: string, chosen: PageId[]) {
  const isFree = (id: PageId) =>
    findTab(id)?.line.kind !== "asking" && !current().work.some((work) => work.id === id);
  const free = chosen.filter(isFree);
  if (!free.length) return notify("These notes are still working. Wait, or press Stop.");
  updateMany({ draft: "" });
  update({ isNotchOpen: true }); // where their progress is
  const answers = await Promise.all(
    free.map(async (id) => {
      const asking: LineState = { kind: "asking", text, target: null };
      updatePage(() => ({ line: asking }), id);
      const answer = await ask("ask", id, text, null);
      if (!answer) finish(asking);
      return answer;
    }),
  );
  if (!answers.some(Boolean)) return updateMany({ draft: text });
  if (free.length < chosen.length)
    notify(`Asked ${free.length} of ${chosen.length}. The others are still working.`, 5000);
}

/** Ask for one answer from these notes, or from those that fit best. */
async function askTogether(text: string, chosen: PageId[] | null) {
  const asking: LineState = { kind: "asking", text, target: null };
  updateMany({ line: asking });
  if (!(await ask("ask_all", text, chosen))) finish(asking);
}

/** End this step of a line, wherever it is by now, unless another one began. */
function finish(step: LineState, change: Partial<Composer> = {}) {
  const tab = current().tabs.find(({ line }) => line === step);
  if (tab) updatePage(() => ({ ...change, line: READY }), tab.page.id);
  else if (current().many.line === step) updateMany({ ...change, line: READY });
}

export function stopLine() {
  const now = composer();
  if (!now) return;
  const { line } = now;
  finish(line);
  if (line.kind !== "asking") return;
  const question = current().work.find(({ kind }) => kind === "question");
  const id = now === current().many ? question?.id : openPage()?.page.id;
  if (id) void ask("stop_ask", id);
}

/** Stop a request from the list of what runs. */
export function stopWork(id: PageId) {
  const isQuestion = current().work.some((work) => work.id === id && work.kind === "question");
  if (isQuestion) updateMany({ line: READY });
  else updatePage(({ line }) => (line.kind === "asking" ? { line: READY } : {}), id);
  void ask("stop_ask", id);
}

// --- speaking

/** The step of whichever line listens, also when another note is shown by now. */
function listeningLine() {
  const lines = [...current().tabs.map(({ line }) => line), current().many.line];
  return lines.find((line) => line.kind === "listening") ?? null;
}

export async function listen() {
  if (!canAsk() || listeningLine()) return;
  const started = ask("listen").then((answer) => answer !== null);
  const listening: LineState = { kind: "listening", end: "hold", started };
  updateComposer({ line: listening });
  if (!(await started)) finish(listening);
}

/** Put another step in the place of this one, in the line that it belongs to. */
function goOn(step: LineState, next: LineState) {
  const tab = current().tabs.find(({ line }) => line === step);
  if (tab) updatePage(() => ({ line: next }), tab.page.id);
  else if (current().many.line === step) updateMany({ line: next });
}

/** Stop listening, and add the words to the line. */
export async function finishListening() {
  const line = listeningLine();
  if (line?.kind !== "listening") return;
  const transcribing: LineState = { kind: "transcribing" };
  goOn(line, transcribing);
  if (!(await line.started)) return finish(transcribing);
  const tab = current().tabs.find((open) => open.line === transcribing);
  const holder = tab ?? (current().many.line === transcribing ? current().many : null);
  if (!holder) return; // stopped, or the note was closed
  // The name of a box is replaced, unless it was changed already.
  const before = tab && tab.draft === chosenLabel(tab) ? "" : holder.draft;
  const spoken = await ask("heard", before);
  finish(transcribing, spoken?.text ? { draft: spoken.text } : {});
  if (spoken?.text) setTimeout(focusEndOfLine);
  else if (spoken) notify("Nothing was heard. Try again, or type.");
}

export const isListening = () => listeningLine() !== null;

let pressedAt = 0;

/** Speak was pressed: to begin, or a second time to end. */
export function pressSpeak() {
  if (isListening()) return void finishListening();
  pressedAt = Date.now();
  void listen();
}

/** Speak was let go. A long press ends here, and a short one listens until the next. */
export function releaseSpeak() {
  const isLong = Date.now() - pressedAt > LONG_PRESS_MS;
  const line = listeningLine();
  if (pressedAt && line?.kind === "listening") {
    if (isLong) void finishListening();
    else goOn(line, { ...line, end: "click" });
  }
  pressedAt = 0;
}

/** Letting go of the keys that began it. */
export function releaseKeys() {
  const line = listeningLine();
  if (line?.kind === "listening" && line.end === "hold") void finishListening();
}

const lineInput = () => document.querySelector<HTMLInputElement>("#say");

export const focusLine = () => lineInput()?.focus();

export const selectLine = () => lineInput()?.select();

function focusEndOfLine() {
  const input = lineInput();
  if (!input) return;
  input.focus();
  input.setSelectionRange(input.value.length, input.value.length);
  input.scrollLeft = input.scrollWidth;
}
