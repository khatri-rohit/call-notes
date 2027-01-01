import { flushSync } from "react-dom";
import type { Answers, Mode, NoteId, NotesPage, PageId } from "../contract";
import { rememberNotes } from "../lib/motion";
import { keepAtEnd, scrollToStart } from "../lib/scroll";
import { ask } from "../python";
import {
  current,
  findTab,
  isLocked,
  openNotes,
  openPage,
  updatePage,
  type AnyPage,
} from "../state";
import { hideToast, notify } from "../toast";
import { dropTab, go, lastStep, putTab } from "./go";
import { shownNotes } from "./move";
import { openPageById, openStart } from "./start";

/** The questions that change a page and answer with the page as it is now. */
type PageChange = Exclude<
  { [Q in keyof Answers]: Answers[Q] extends { page: AnyPage } ? Q : never }[keyof Answers],
  "open" | "new_page" | "call_state"
>;

export function showPage(page: AnyPage) {
  putTab(page);
  go({ kind: "page", id: page.id });
}

/** Show an open note as it was left, and then as it is now. */
export async function showTab(id: PageId, isBack = false) {
  const tab = findTab(id);
  if (!tab) return;
  go({ kind: "page", id }, { isBack, scroll: tab.scroll });
  if (tab.page.state === "page" && tab.page.is_live) return; // events keep it up to date
  const answer = await ask("open", id);
  if (answer) refreshPage(answer.page);
}

/** Close a note. What runs on it goes on, and can still be seen in the line. */
export async function closeTab(id: PageId) {
  const { tabs } = current();
  const at = tabs.findIndex(({ page }) => page.id === id);
  const isShown = openPage()?.page.id === id;
  const next = tabs[at + 1] ?? tabs[at - 1];
  if (isShown && next) await showTab(next.page.id, true);
  else if (isShown) await openStart(true);
  dropTab(id);
}

/** Go back to where the user was before, at the same place. */
export async function goBack() {
  const step = lastStep();
  if (step?.kind !== "page") return openStart(true, step?.scroll);
  if (findTab(step.id)) return showTab(step.id, true);
  await openPageById(step.id, true);
}

/** Put a newer version of a page in place of the one that is open. */
export function refreshPage(page: AnyPage) {
  updatePage(() => ({ page }), page.id);
}

const FRESH_MS = 3600;

/** Show the notes of the running call, and mark the new ones for a moment. */
export function showNewNotes(page: AnyPage, ids: NoteId[]) {
  const fresh = new Set(ids);
  keepAtEnd(() => updatePage(() => ({ page, fresh }), page.id));
  setTimeout(
    () => updatePage((open) => (open.fresh === fresh ? { fresh: new Set() } : {}), page.id),
    FRESH_MS,
  );
}

/** Change the open page. Returns whether that worked. */
export async function changePage(change: PageChange, ...args: unknown[]) {
  const id = openPage()?.page.id;
  return id ? changePageOf(id, change, ...args) : false;
}

/** These put back the whole page, also the part that a request is changing. */
const WHOLE_PAGE: PageChange[] = ["undo", "redo", "improve"];

async function changePageOf(id: PageId, change: PageChange, ...args: unknown[]) {
  const page = findTab(id)?.page;
  if (WHOLE_PAGE.includes(change) && page?.state === "page" && isLocked(page)) {
    notify("This note is being updated. Wait, or press Stop.");
    return false;
  }
  // Its Undo would take back this change, and not the one that the message is about.
  const { undo } = current().toast;
  if (undo && undo !== "home" && undo.page === id) hideToast();
  const answer = await ask(change, id, ...args);
  if (!answer) return false;
  updatePage(({ selection, draft }) => {
    const isThere =
      answer.page.state === "page" &&
      answer.page.blocks.some((block) => block.id === selection?.block);
    return {
      page: answer.page,
      changed: null,
      selection: selection && isThere ? { block: selection.block, node: null } : null,
      draft: selection?.node ? "" : draft,
    };
  }, id);
  return true;
}

/** Say that something was removed, and offer it back. */
export function sayRemoved() {
  const page = openPage()?.page.id;
  notify("Removed", 6000, page ? { page } : null);
}

export async function removeNote(id: NoteId) {
  if (await changePage("remove_note", id)) sayRemoved();
}

/** Take back the change that the message is about, also when another note is shown. */
export async function undoFromToast(id: PageId) {
  hideToast();
  await changePageOf(id, "undo");
}

/** Change between the notes and the conversation. Each note travels to its other place. */
export function showConversation(isConversation: boolean) {
  const page = openNotes();
  if (!page || openPage()?.isConversation === isConversation) return;
  const travel = rememberNotes();
  flushSync(() =>
    updatePage(({ draft, selection }) => ({
      isConversation,
      explained: null,
      selection: null,
      draft: selection?.node ? "" : draft,
    })),
  );
  scrollToStart(page.is_live);
  travel(isConversation ? ".row .n,.row q" : "h2");
}

/** Open or close the words behind a note. */
export function explain(id: NoteId) {
  updatePage(({ explained }) => ({
    explained: explained === id ? null : id,
    fresh: new Set(),
  }));
}

/** Go to the next or previous note, and stay at the ends. */
export function reachNote(page: NotesPage, step: 1 | -1) {
  const notes = shownNotes(page);
  if (!notes.length) return;
  const at = notes.findIndex((note) => note.id === openPage()?.reached);
  const next = notes[Math.min(Math.max(at + step, 0), notes.length - 1)];
  updatePage(() => ({ reached: next.id }));
  document
    .querySelector(`.it[data-n="${CSS.escape(next.id)}"]`)
    ?.scrollIntoView({ block: "nearest" });
}

export async function addNote(kind: "note" | "task", text: string) {
  if (text) await changePage(`add_${kind}`, text);
  updatePage(() => ({ adding: null }));
}

export async function copyPage() {
  if (await ask("copy", openPage()?.page.id)) notify("Copied");
}

export async function copyText(text: string) {
  if (await ask("copy_text", text)) notify("Copied");
}

export async function deletePage() {
  const id = openPage()?.page.id;
  if (!id || !(await ask("delete", id))) return;
  notify("Moved to the Windows recycle bin");
  await leave(id);
}

const MODE_NAMES: Record<Mode, string> = { work: "Work", personal: "Personal" };

/** The mode that a page can go to from here. */
export function otherMode(mode: Mode) {
  const other: Mode = mode === "work" ? "personal" : "work";
  return { mode: other, name: MODE_NAMES[other] };
}

/** Take the open page to the other mode. It is no longer here, so the list is shown. */
export async function movePage() {
  const { mode, name } = otherMode(current().mode);
  const id = openPage()?.page.id;
  if (!id || !(await ask("move_page", id, mode))) return;
  notify(`Moved to ${name}`);
  await leave(id);
}

/** Show the list, because this page is no longer here. */
async function leave(id: PageId) {
  await openStart(true);
  dropTab(id);
}

/** Make a copy of the open page in the other mode. This one stays open. */
export async function copyPageToOther() {
  const { mode, name } = otherMode(current().mode);
  if (await ask("copy_page", openPage()?.page.id, mode)) notify(`Copied to ${name}`);
}

/** Mark what the full pass changed. */
export const showPass = () =>
  updatePage(({ pass }) => ({ fresh: new Set(pass?.notes), pass: null }));
