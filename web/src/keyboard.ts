import { markLine, startCall } from "./actions/call";
import {
  canAsk,
  choosePart,
  finishListening,
  focusLine,
  isListening,
  listen,
} from "./actions/line";
import { changePage, explain, reachNote, showConversation } from "./actions/page";
import { current, openNotes, openPage, updateCall } from "./state";

const CONTROLS = "button,select,input,[contenteditable]";

/** Whether a key writes a letter, and is no shortcut. */
const isLetter = (event: KeyboardEvent) =>
  event.key.length === 1 && !event.ctrlKey && !event.metaKey && !event.altKey;

/** Do what a key means everywhere. What it means in a field is up to that field. */
export function onKeyDown(event: KeyboardEvent) {
  if (event.code === "Space" && event.ctrlKey && (canAsk() || isListening())) {
    event.preventDefault();
    if (!event.repeat) void listen();
    return;
  }
  if (event.key === "Escape" && current().call?.isPanelOpen)
    return updateCall({ isPanelOpen: false });
  const isInControl = event.target instanceof Element && !!event.target.closest(CONTROLS);
  if (event.ctrlKey ? onShortcut(event) : !isInControl && onPlainKey(event))
    event.preventDefault();
}

/** Letting go of Space or Ctrl ends what they began. */
export function onKeyUp(event: KeyboardEvent) {
  const line = openPage()?.line;
  const isHeld = line?.kind === "listening" && line.end === "hold";
  if (isHeld && (event.code === "Space" || event.key === "Control")) void finishListening();
}

/** Do what a key with Ctrl means. Returns whether it means anything here. */
function onShortcut(event: KeyboardEvent) {
  const page = openNotes();
  const isTyping =
    event.target instanceof Element && event.target.closest("input,[contenteditable]");
  switch (event.key.toLowerCase()) {
    case "f":
      document.querySelector<HTMLInputElement>("#find")?.focus();
      return true;
    case "m":
      if (!event.altKey || !page?.is_live) return false;
      void markLine();
      return true;
    case "1":
    case "2":
      if (!page?.is_call) return false;
      showConversation(event.key === "2");
      return true;
    case "z":
      if (!page || page.is_live || isTyping) return false;
      void changePage("undo");
      return true;
    default:
      return false;
  }
}

/** Do what a key means outside of buttons and fields. Returns whether it means anything. */
function onPlainKey(event: KeyboardEvent) {
  if (current().view?.kind === "start" && event.key === "Enter") {
    void startCall();
    return true;
  }
  const page = openNotes();
  if (!page) return false;
  if (page.is_live && isLetter(event)) {
    updateCall({ typed: event.key });
    return true;
  }
  if (onNoteKey(event)) return true;
  if (event.key === "Escape") choosePart(null);
  // The letter itself is not prevented, so that it is typed into the line.
  else if (canAsk() && isLetter(event)) focusLine();
  return false;
}

/** Move between notes, and tick or explain the one that is reached. */
function onNoteKey(event: KeyboardEvent) {
  const page = openNotes();
  if (!page?.notes.length || openPage()?.isConversation) return false;
  if (event.key === "ArrowDown" || event.key === "ArrowUp") {
    reachNote(page, event.key === "ArrowDown" ? 1 : -1);
    return true;
  }
  const note = page.notes.find(({ id }) => id === openPage()?.reached);
  if (event.key === " " && note?.content.kind === "task") {
    void changePage("tick", note.id, !note.content.done);
    return true;
  }
  if (event.key.toLowerCase() === "w" && note) {
    explain(note.id);
    return true;
  }
  return false;
}
