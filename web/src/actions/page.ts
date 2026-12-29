import { flushSync } from "react-dom";
import type { Answers, Mode, NoteId, NotesPage } from "../contract";
import { rememberNotes } from "../lib/motion";
import { keepAtEnd, scrollToStart } from "../lib/scroll";
import { ask } from "../python";
import {
  current,
  openNotes,
  openPage,
  update,
  updatePage,
  type AnyPage,
  type OpenPage,
} from "../state";
import { notify } from "../toast";
import { openStart } from "./start";

/** The questions that change a page and answer with the page as it is now. */
type PageChange = Exclude<
  { [Q in keyof Answers]: Answers[Q] extends { page: AnyPage } ? Q : never }[keyof Answers],
  "open" | "new_page" | "call_state"
>;

const NOTHING_YET: Omit<OpenPage, "page"> = {
  kind: "page",
  isConversation: false,
  explained: null,
  reached: null,
  fresh: new Set(),
  adding: null,
  selection: null,
  changed: null,
  line: { kind: "ready" },
  draft: "",
  progress: "",
  pass: null,
};

export function showPage(page: AnyPage) {
  update({ view: { ...NOTHING_YET, page } });
  scrollToStart();
}

/** Put a newer version of the same page in place of the one that is shown. */
export function refreshPage(page: AnyPage) {
  updatePage((open) => (open.page.id === page.id ? { page } : {}));
}

const FRESH_MS = 3600;

/** Show the notes of the running call, and mark the new ones for a moment. */
export function showNewNotes(page: AnyPage, ids: NoteId[]) {
  if (openPage()?.page.id !== page.id) return;
  const fresh = new Set(ids);
  keepAtEnd(() => updatePage(() => ({ page, fresh })));
  setTimeout(
    () => updatePage((open) => (open.fresh === fresh ? { fresh: new Set() } : {})),
    FRESH_MS,
  );
}

/** Change the open page. Returns whether that worked. */
export async function changePage(change: PageChange, ...args: unknown[]) {
  const id = openPage()?.page.id;
  const answer = await ask(change, id, ...args);
  if (!answer) return false;
  updatePage(({ page, selection, draft }) => {
    if (page.id !== answer.page.id) return {};
    const isThere =
      answer.page.state === "page" &&
      answer.page.blocks.some((block) => block.id === selection?.block);
    return {
      page: answer.page,
      changed: null,
      selection: selection && isThere ? { block: selection.block, node: null } : null,
      draft: selection?.node ? "" : draft,
    };
  });
  return true;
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
  const at = page.notes.findIndex((note) => note.id === openPage()?.reached);
  const next = page.notes[Math.min(Math.max(at + step, 0), page.notes.length - 1)];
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
  if (!(await ask("delete", openPage()?.page.id))) return;
  notify("Moved to the Windows recycle bin");
  await openStart();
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
  if (!(await ask("move_page", openPage()?.page.id, mode))) return;
  notify(`Moved to ${name}`);
  await openStart();
}

/** Make a copy of the open page in the other mode. This one stays open. */
export async function copyPageToOther() {
  const { mode, name } = otherMode(current().mode);
  if (await ask("copy_page", openPage()?.page.id, mode)) notify(`Copied to ${name}`);
}

/** Mark what the full pass changed. */
export const showPass = () =>
  updatePage(({ pass }) => ({ fresh: new Set(pass?.notes), pass: null }));
