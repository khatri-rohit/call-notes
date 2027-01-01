import { markLine, startCall } from "./actions/call";
import {
  canAsk,
  choosePart,
  focusLine,
  isListening,
  listen,
  releaseKeys,
} from "./actions/line";
import { undoAtHome } from "./actions/home";
import { stepBlock, stepNote } from "./actions/move";
import {
  changePage,
  closeTab,
  explain,
  goBack,
  reachNote,
  showConversation,
  showTab,
} from "./actions/page";
import type { NotesPage } from "./contract";
import { current, inWork, openNotes, openPage, update, updateCall } from "./state";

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
  if (event.key === "Escape" && current().isNotchOpen) return update({ isNotchOpen: false });
  if (event.altKey && !event.ctrlKey && onAltKey(event)) return event.preventDefault();
  const isInControl = event.target instanceof Element && !!event.target.closest(CONTROLS);
  if (event.ctrlKey ? onShortcut(event) : !isInControl && onPlainKey(event))
    event.preventDefault();
}

/** Letting go of Space or Ctrl ends what they began. */
export function onKeyUp(event: KeyboardEvent) {
  if (event.code === "Space" || event.key === "Control") releaseKeys();
}

/** Whether the reached note is in a list that a request is changing. */
const isReachedLocked = (page: NotesPage) =>
  page.notes.some(
    ({ id, group }) => id === openPage()?.reached && inWork(page).groups.includes(group),
  );

/** Alt with an arrow: back, or move what is reached or chosen. */
function onAltKey(event: KeyboardEvent) {
  const isTyping =
    event.target instanceof Element && event.target.closest("input,[contenteditable]:focus");
  if (event.key === "ArrowLeft" && current().trail.length) {
    void goBack();
    return true;
  }
  if (isTyping || (event.key !== "ArrowUp" && event.key !== "ArrowDown")) return false;
  const step = event.key === "ArrowUp" ? -1 : 1;
  const page = openNotes();
  const open = openPage();
  if (!page || page.is_live || !open || open.isConversation) return false;
  if (open.selection) void stepBlock(page, open.selection.block, step);
  else if (open.reached && !isReachedLocked(page)) void stepNote(page, open.reached, step);
  return true;
}

/** Show the next open note. */
function showNextTab(step: 1 | -1) {
  const { tabs } = current();
  if (!tabs.length) return;
  const at = tabs.findIndex((tab) => tab === openPage());
  const next = tabs[(Math.max(at, step > 0 ? -1 : 0) + step + tabs.length) % tabs.length];
  void showTab(next.page.id);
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
      if (current().view?.kind === "start" && !isTyping) {
        void undoAtHome();
        return true;
      }
      if (!page || page.is_live || isTyping) return false;
      void changePage(event.shiftKey ? "redo" : "undo");
      return true;
    case "y":
      if (!page || page.is_live || isTyping) return false;
      void changePage("redo");
      return true;
    case "tab":
      showNextTab(event.shiftKey ? -1 : 1);
      return true;
    case "w":
      if (!openPage()) return false;
      void closeTab(openPage()!.page.id);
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
    if (isReachedLocked(page)) return true;
    void changePage("tick", note.id, !note.content.done);
    return true;
  }
  if (event.key.toLowerCase() === "w" && note) {
    explain(note.id);
    return true;
  }
  return false;
}
