import type { BlockId } from "../contract";
import { ask } from "../python";
import { openNotes, openPage, updatePage, type LineState, type OpenPage } from "../state";
import { notify } from "../toast";
import { changePage } from "./page";

const READY: LineState = { kind: "ready" };
const LONG_PRESS_MS = 400;

/** Whether the line takes a request now. */
export function canAsk() {
  const page = openNotes();
  return !!page && !page.is_live && openPage()?.line.kind === "ready";
}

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
  updatePage((open) => {
    const selection = block === null ? null : { block, node };
    const label = chosenLabel({ ...open, selection });
    return { selection, draft: label ?? (open.selection?.node ? "" : open.draft) };
  });
}

export async function removeChosen() {
  const selection = openPage()?.selection;
  if (selection?.node) await changePage("remove_node", selection.block, selection.node);
  else await changePage("remove_block", selection?.block);
}

/** Send what is in the line: a new name for the chosen box, or a request. */
export async function sendLine() {
  const open = openPage();
  const text = open?.draft.trim();
  if (!open || !text || !canAsk()) return;
  const { selection } = open;
  if (selection?.node) {
    await changePage("rename_node", selection.block, selection.node, text);
    return;
  }
  // The draft stays until the answer is there, in case it has to be tried again.
  const asking: LineState = { kind: "asking", text, target: chosenBlock(open) };
  updatePage(() => ({ line: asking }));
  if (!(await ask("ask", open.page.id, text, selection?.block ?? null))) finish(asking);
}

/** End this step of the line, unless it was stopped or another one began. */
function finish(step: LineState, change: Partial<OpenPage> = {}) {
  updatePage(({ line }) => (line === step ? { ...change, line: READY } : {}));
}

export function stopLine() {
  const isAsking = openPage()?.line.kind === "asking";
  updatePage(() => ({ line: READY }));
  if (isAsking) void ask("stop_ask");
}

// --- speaking

export async function listen() {
  if (!canAsk()) return;
  const started = ask("listen").then((answer) => answer !== null);
  const listening: LineState = { kind: "listening", end: "hold", started };
  updatePage(() => ({ line: listening }));
  if (!(await started)) finish(listening);
}

/** Stop listening, and add the words to the line. */
export async function finishListening() {
  const line = openPage()?.line;
  if (line?.kind !== "listening") return;
  const transcribing: LineState = { kind: "transcribing" };
  updatePage(() => ({ line: transcribing }));
  if (!(await line.started)) return finish(transcribing);
  const open = openPage();
  if (open?.line !== transcribing) return; // stopped, or another page is open
  // The name of a box is replaced, unless it was changed already.
  const before = open.draft === chosenLabel(open) ? "" : open.draft;
  const spoken = await ask("heard", before);
  finish(transcribing, spoken?.text ? { draft: spoken.text } : {});
  if (spoken?.text) setTimeout(focusEndOfLine);
  else if (spoken) notify("Nothing was heard. Try again, or type.");
}

export const isListening = () => openPage()?.line.kind === "listening";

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
  const line = openPage()?.line;
  if (pressedAt && line?.kind === "listening") {
    if (isLong) void finishListening();
    else updatePage(() => ({ line: { ...line, end: "click" } }));
  }
  pressedAt = 0;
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
