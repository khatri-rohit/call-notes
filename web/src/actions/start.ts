import type { ListedTask, Mode, StartPage } from "../contract";
import { ask } from "../python";
import { current, INITIAL, update, updateCall } from "../state";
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

export async function loadTasks(withOlder = false) {
  const tasks = await ask("open_tasks", withOlder);
  if (tasks) update({ tasks });
}

/** Show the start page: at once with what is known, or else when Python has answered. */
export async function openStart() {
  const loading = Promise.all([loadStart(), loadPages(), loadTasks()]);
  if (!current().start) await loading;
  update({ view: { kind: "start" } });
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

export async function openPageById(id: string) {
  const answer = await ask("open", id);
  if (answer) showPage(answer.page);
}

export async function makePage() {
  const answer = await ask("new_page");
  if (answer) showPage(answer.page);
}
