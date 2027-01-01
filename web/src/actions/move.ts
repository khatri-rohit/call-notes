/** Moving notes, blocks and sections. Each function says it in the words of Python: put this
 * before that, or at the end. */
import type { BlockId, NoteId, NotesPage } from "../contract";
import { updatePage } from "../state";
import { notify } from "../toast";
import { changePage } from "./page";

/** The headings of a page, with the notes below each one as they are shown. */
export const sectionsOf = (page: NotesPage) =>
  page.headings.map((name) => ({
    name,
    notes: page.notes.filter((note) => note.group === name),
  }));

/** The notes from top to bottom, as they are shown. */
export const shownNotes = (page: NotesPage) => sectionsOf(page).flatMap(({ notes }) => notes);

/** Put a note under a heading, before another note or at its end. */
export async function moveNote(
  page: NotesPage,
  id: NoteId,
  heading: string,
  before: NoteId | null,
) {
  const section = sectionsOf(page).find(({ name }) => name === heading);
  const at = section?.notes.findIndex((note) => note.id === id) ?? -1;
  const next = section?.notes[at + 1]?.id ?? null;
  if (!section || (at >= 0 && (before === id || before === next))) return; // it is there
  if (!(await changePage("move_note", id, heading, before))) return;
  updatePage(() => ({ reached: id }));
  if (at < 0) notify(`Moved to ${heading}`, 5000, { page: page.id });
}

/** Move a note one place up or down, also into the section before or after. */
export async function stepNote(page: NotesPage, id: NoteId, step: 1 | -1) {
  const sections = sectionsOf(page);
  const at = sections.findIndex(({ notes }) => notes.some((note) => note.id === id));
  if (at < 0) return;
  const ids = sections[at].notes.map((note) => note.id);
  const place = ids.indexOf(id);
  const isInside = step < 0 ? place > 0 : place < ids.length - 1;
  const target = sections[isInside ? at : at + step];
  if (!target) return;
  const first = target.notes[0]?.id ?? null;
  const before = isInside
    ? (ids[step < 0 ? place - 1 : place + 2] ?? null)
    : step < 0
      ? null
      : first;
  const isByHandle = handleHasFocus();
  await moveNote(page, id, target.name, before);
  if (isByHandle) focusHandle(`[data-n="${CSS.escape(id)}"]`);
}

export async function moveBlock(page: NotesPage, id: BlockId, before: BlockId | null) {
  const at = page.blocks.findIndex((block) => block.id === id);
  if (before === id || before === (page.blocks[at + 1]?.id ?? null)) return;
  await changePage("move_block", id, before);
}

/** Move a table, a diagram or a text one place up or down. */
export async function stepBlock(page: NotesPage, id: BlockId, step: 1 | -1) {
  const ids = page.blocks.map((block) => block.id);
  const at = ids.indexOf(id);
  if (!ids[at + step]) return;
  const isByHandle = handleHasFocus();
  await moveBlock(page, id, ids[step < 0 ? at - 1 : at + 2] ?? null);
  if (isByHandle) focusHandle(`[data-b="${CSS.escape(id)}"]`);
}

/** Move a section past the next one that is shown. This counts for every note. */
export async function stepSection(page: NotesPage, name: string, step: 1 | -1) {
  const shown = sectionsOf(page)
    .filter(({ notes }) => notes.length)
    .map((section) => section.name);
  const at = shown.indexOf(name);
  if (!shown[at + step]) return;
  await changePage("move_section", name, shown[step < 0 ? at - 1 : at + 2] ?? null);
}

const handleHasFocus = () => !!document.activeElement?.matches(".handle");

/** What moved to another section is drawn anew, so its handle needs the focus again. */
const focusHandle = (element: string) =>
  document.querySelector<HTMLElement>(`${element} .handle`)?.focus();
