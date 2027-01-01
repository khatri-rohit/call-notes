import type { ListedTask, Mode, PageId, Place, StartPage } from "../contract";
import { ask } from "../python";
import { current, INITIAL, update, updateCall } from "../state";
import { dropAll, go, putTab } from "./go";
import { showPage } from "./page";

export type Part = "app" | "speaker" | "microphone";

export async function loadStart() {
  const start = await ask("start_page");
  if (start) update({ start });
}

export async function loadPages() {
  const found = await ask("pages", current().search);
  if (found) update({ pages: found.pages });
}

export async function loadTasks() {
  const tasks = await ask("open_tasks", current().hasOlderTasks);
  if (tasks) update({ tasks });
}

/** Show tasks from long ago too, until the home page is opened anew. */
export async function showOlderTasks() {
  update({ hasOlderTasks: true });
  await loadTasks();
}

/** Show the start page: at once with what is known, or else when Python has answered. */
export async function openStart(isBack = false, scroll = 0) {
  update({ hasOlderTasks: false });
  const loading = Promise.all([loadStart(), loadPages(), loadTasks()]);
  if (!current().start) await loading;
  go({ kind: "start" }, { isBack, scroll });
}

/** Record something else from now on. It is shown at once, and Python says what is used. */
export async function choose(part: Part, name: string) {
  const { start } = current();
  if (start) update({ start: withChoice(start, part, name) });
  const answer = await ask("choose", part, name);
  if (!answer) return loadStart();
  update({ start: answer });
  updateCall({ app: answer.app || "all sound" });
}

function withChoice(start: StartPage, part: Part, name: string): StartPage {
  if (part === "app") return { ...start, app: name };
  const used = name || start[`default_${part}`];
  return { ...start, [part]: used, [`follows_${part}`]: !name };
}

export async function loadMode() {
  const answer = await ask("current_mode");
  if (answer) update({ mode: answer.mode });
}

/** Show the other mode. Nothing of the one before stays on the screen meanwhile. */
export async function switchMode(mode: Mode) {
  if (mode === current().mode) return;
  const answer = await ask("switch_mode", mode);
  if (!answer) return;
  const { search, pages, hits, tasks } = INITIAL;
  dropAll();
  update({ mode: answer.mode, search, pages, hits, tasks });
  await openStart();
}

/** Put a topic on the list of what to learn. Returns whether that worked. */
export async function addTopic(topic: string) {
  if (!(await ask("add_topic", topic))) return false;
  await Promise.all([loadTasks(), loadPages()]);
  return true;
}

let searchTimer: ReturnType<typeof setTimeout>;

/** Search when the user stops typing for a moment. */
export function search(words: string) {
  update({ search: words });
  clearTimeout(searchTimer);
  searchTimer = setTimeout(async () => {
    const found = await ask("search", words);
    if (found && current().search === words) update(found);
  }, 200);
}

export async function tickTask(task: ListedTask) {
  await ask("tick", task.page, task.note, true);
  await loadTasks();
}

export async function openPageById(id: PageId, isBack = false) {
  const answer = await ask("open", id);
  if (!answer) return;
  putTab(answer.page);
  go({ kind: "page", id: answer.page.id }, { isBack });
}

/** What runs already, and where the line was left. */
export async function loadNotch() {
  const [work, notch] = await Promise.all([ask("work"), ask("notch_place")]);
  update({ work: work?.work ?? [], place: notch?.place ?? "bottom" });
}

/** Let the line float somewhere else. It moves at once, and Python remembers it. */
export async function moveNotch(place: Place) {
  if (place === current().place) return;
  update({ place });
  await ask("move_notch", place);
}

export async function makePage() {
  const answer = await ask("new_page");
  if (answer) showPage(answer.page);
}
