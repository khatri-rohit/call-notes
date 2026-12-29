/** The window with a pretend Python. Every test does what a user does, and looks at what the
 * user sees or what Python is asked. All words are made up. */
import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, expect, test, vi } from "vitest";
import { App } from "../src/App";
import type {
  Answers,
  DiagramBlock,
  NotesPage,
  NoteView,
  PythonEvent,
  SettingsPage,
  StartPage,
} from "../src/contract";
import { INITIAL, update } from "../src/state";

type Failure = { error: string };
type Pretend = {
  [Question in keyof Answers]?: (
    ...args: unknown[]
  ) => Answers[Question] | Failure | Promise<Answers[Question] | Failure>;
};
let calls: [string, ...unknown[]][];
let answers: Pretend;

const asked = (name: keyof Answers) =>
  calls.filter(([question]) => question === name).map(([, ...args]) => args);
const button = (name: string | RegExp) => screen.getByRole("button", { name });
const receive = (event: PythonEvent) => act(() => window.receive(event));
const text = () => document.querySelector("#p")?.textContent ?? "";
const say = () => screen.getByRole<HTMLInputElement>("textbox", { name: /Ask for something/ });
const caption = () => document.querySelector(".cap")?.textContent;
const notes = () => screen.queryAllByLabelText("Note");

const task = (id: string, words: string): NoteView => ({
  id,
  group: "For me",
  content: {
    kind: "task",
    text: words,
    owner: "Me",
    deadline: "",
    earlier_deadline: "",
    done: false,
  },
  quotes: [{ at: 1, speaker: "Me", text: "send it" }],
});
const FLOW: DiagramBlock = {
  id: "b1",
  kind: "diagram",
  title: "Flow",
  nodes: [
    { id: "n1", label: "Start", kind: "start", moved_x: 0, moved_y: 0 },
    { id: "n2", label: "Pay", kind: "step", moved_x: 0, moved_y: 0 },
  ],
  edges: [{ source: "n1", target: "n2", label: "" }],
};
const makePage = (more: Partial<NotesPage> = {}): NotesPage => ({
  id: "c1",
  mode: "work",
  state: "page",
  heading: "Launch",
  title: "Launch",
  when: "Today",
  length: "5:00",
  them: "Asha",
  app: "Cliq",
  is_call: true,
  is_live: false,
  is_improving: false,
  has_audio: true,
  can_undo: false,
  unheard: "",
  headings: ["For me", "For Asha", "Decided"],
  opening: [],
  notes: [task("i1", "Send Q&A")],
  blocks: [],
  lines: [{ start: 1, speaker: "Me", text: "I send it today" }],
  changes: [],
  ...more,
});
const START: StartPage = {
  app: "Cliq",
  apps: ["Cliq", "Teams"],
  microphone: "Headset",
  microphones: ["Headset", "Laptop"],
  speaker: "Speakers",
  speakers: ["Speakers"],
  follows_microphone: true,
  follows_speaker: true,
  default_microphone: "Headset",
  default_speaker: "Speakers",
  ready: "Ready.",
  is_problem: false,
  is_cloud: false,
};
const SETTINGS: SettingsPage = {
  needs_setup: false,
  locked: [],
  in_call: false,
  your_name: "Sam",
  summary_language: "English",
  vocabulary: "",
  summary_provider: "ollama",
  summary_url: "http://127.0.0.1:11434",
  summary_model: "small",
  has_api_key: false,
  is_cloud: false,
  language: "",
  speech_device: "cuda",
  keep_audio: "yes",
  data_dir: "C:\\calls",
  speech_ready: true,
};

beforeEach(() => {
  update(INITIAL);
  calls = [];
  answers = {
    current_mode: () => ({ mode: "work" }),
    call_state: () => ({ call: null }),
    settings_page: () => SETTINGS,
    save_settings: () => ({ applied: "now", settings: SETTINGS }),
    start_page: () => START,
    pages: () => ({ pages: [{ id: "c1", day: "Today", heading: "Launch", about: "" }] }),
    open_tasks: () => ({ mine: [], theirs: [], older: 0 }),
    open: () => ({ page: makePage() }),
  };
  const api = new Proxy({} as NonNullable<Window["pywebview"]>["api"], {
    get:
      (_, name: keyof Answers) =>
      async (...args: unknown[]) => {
        calls.push([name, ...args]);
        return answers[name]?.(...args) ?? { page: makePage() };
      },
  });
  window.pywebview = { api };
  Element.prototype.scrollTo = () => {};
  Element.prototype.scrollIntoView = () => {};
  window.matchMedia = () => ({ matches: true }) as MediaQueryList;
});
afterEach(() => {
  cleanup();
  vi.useRealTimers();
});

async function openStart() {
  render(<App />);
  await screen.findByRole("button", { name: "Start" });
}
async function openPage(page = makePage()) {
  answers.open = () => ({ page });
  await openStart();
  fireEvent.click(button(/Launch/));
  await screen.findByRole("button", { name: "Delete" });
}
async function openCall(page = makePage({ is_live: true })) {
  answers.call_state = () => ({ call: { app: "Cliq", seconds: 60 }, page });
  render(<App />);
  await screen.findByRole("button", { name: "End call" });
}
/** Change a text in place, and leave it. */
async function edit(element: HTMLElement, words: string) {
  act(() => element.focus());
  element.textContent = words;
  act(() => element.blur());
  await act(() => new Promise((done) => setTimeout(done, 200)));
}

test("the microphone is shown and can be changed, also when one app is recorded", async () => {
  await openStart();
  const choice = screen.getByRole("combobox", { name: "Microphone" });
  expect(choice).toHaveProperty("value", "");
  answers.choose = () => ({ ...START, microphone: "Laptop", follows_microphone: false });
  fireEvent.change(choice, { target: { value: "Laptop" } });
  await waitFor(() => expect(asked("choose")).toEqual([["microphone", "Laptop"]]));
  expect(choice).toHaveProperty("value", "Laptop");
});

test("a choice that Python refuses goes back", async () => {
  await openStart();
  answers.choose = () => ({ error: "Teams cannot be recorded." });
  const choice = screen.getByRole("combobox", { name: "App to record" });
  fireEvent.change(choice, { target: { value: "Teams" } });
  await screen.findByText("Teams cannot be recorded.");
  await waitFor(() => expect(choice).toHaveProperty("value", "Cliq"));
});

test("pressing Start twice asks once", async () => {
  await openStart();
  let finish = (_: Failure) => {};
  answers.start_call = () => new Promise<Failure>((done) => (finish = done));
  fireEvent.click(button("Start"));
  fireEvent.click(await screen.findByRole("button", { name: "Starting" }));
  expect(asked("start_call")).toHaveLength(1);
  await act(async () => finish({ error: "No microphone found." }));
  expect(button("Start")).toHaveProperty("disabled", false);
});

test("search shows what was found, with the words marked and nothing run as code", async () => {
  await openStart();
  const hit = { page: "c1", text: "<b>Q&A</b> page", day: "Today" };
  answers.search = () => ({
    pages: [],
    hits: [hit, hit, hit],
  });
  fireEvent.change(screen.getByRole("searchbox"), { target: { value: "a" } });
  await waitFor(() => expect(document.querySelectorAll(".hits li")).toHaveLength(3));
  const first = document.querySelector(".hits li")!;
  expect(first.textContent).toBe("Today<b>Q&A</b> page");
  expect([...first.querySelectorAll("mark")].map((m) => m.textContent)).toEqual(["A", "a"]);
});

test("one press of Mark keeps one note", async () => {
  await openCall();
  answers.mark = () => ({ page: makePage({ is_live: true }) });
  fireEvent.click(button("Mark"));
  await act(async () => {});
  expect(asked("mark")).toHaveLength(1);
});

test("a note typed in a call is saved once, with its first letter", async () => {
  await openCall();
  answers.add_note = () => ({ page: makePage({ is_live: true }) });
  fireEvent.keyDown(document.body, { key: "b" });
  const field = await screen.findByRole("textbox", { name: "Your note" });
  expect(field).toHaveProperty("value", "b");
  expect(document.activeElement).toBe(field);
  fireEvent.change(field, { target: { value: "book a room" } });
  fireEvent.keyDown(field, { key: "Enter" });
  await waitFor(() => expect(asked("add_note")).toEqual([["c1", "book a room"]]));
});

test("a call ends with one request", async () => {
  await openCall();
  fireEvent.click(button("End call"));
  await act(async () => {});
  expect(asked("end_call")).toHaveLength(1);
});

test("the panel for changing the microphone in a call opens, and closes outside", async () => {
  await openCall();
  fireEvent.click(button(/Recording Cliq/));
  expect(document.querySelector("#now")).not.toBeNull();
  answers.choose = () => ({ ...START, app: "Teams" });
  fireEvent.change(screen.getByRole("combobox", { name: "App to record" }), {
    target: { value: "Teams" },
  });
  await screen.findByRole("button", { name: /Recording Teams/ });
  expect(document.querySelector("#now")).not.toBeNull();
  fireEvent.click(document.querySelector("h1")!);
  expect(document.querySelector("#now")).toBeNull();
});

test("the clock runs, and a caption goes away without becoming a line", async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true });
  await openCall();
  expect(document.querySelector(".rec")!.textContent).toBe("1:00");
  receive({ type: "hearing", speaker: "Them", text: "half a sen" });
  expect(caption()).toBe("Asha: half a sen");
  await act(() => vi.advanceTimersByTimeAsync(6500));
  expect(caption()).toBe("Listening");
  expect(document.querySelector(".rec")!.textContent).toBe("1:06");
  fireEvent.click(button("Conversation"));
  expect(text()).not.toContain("half a sen");
});

test("lines that arrive together are all kept, in order and once", async () => {
  await openCall();
  fireEvent.click(button("Conversation"));
  act(() => {
    for (const start of [9, 5, 7, 5])
      window.receive({
        type: "line",
        line: { start, speaker: "Them", text: `line ${start}` },
      });
  });
  const said = [...document.querySelectorAll(".row q")].map((q) => q.textContent);
  expect(said).toEqual(["I send it today", "line 5", "line 7", "line 9"]);
});

test("a problem hides the caption until it is solved", async () => {
  await openCall();
  receive({
    type: "status",
    lines: "working",
    notes: "behind",
    reason: "Notes are behind. Lines go on.",
  });
  receive({ type: "line", line: { start: 5, speaker: "Me", text: "hello" } });
  expect(caption()).toBe("Notes are behind. Lines go on.");
  receive({ type: "status", lines: "working", notes: "working", reason: "" });
  expect(caption()).toBe("Me: hello");
});

test("a corrected note is saved, and special characters stay as they are", async () => {
  await openPage();
  const note = notes()[0];
  expect(note.textContent).toBe("Send Q&A");
  answers.rewrite = () => ({ page: makePage({ notes: [task("i1", "Send Q&A <now>")] }) });
  await edit(note, "Send Q&A <now> ");
  expect(asked("rewrite")).toEqual([["c1", "i1", "Send Q&A <now>"]]);
  expect(notes()[0].textContent).toBe("Send Q&A <now>");
});

test("a correction that is refused brings the old text back", async () => {
  await openPage();
  answers.rename = () => ({ error: "Try again." });
  await edit(screen.getByLabelText("Title"), "Other");
  expect(document.querySelector("h1")!.textContent).toBe("Launch");
});

test("a marked note can be emptied, which removes it without closing the window", async () => {
  await openPage(makePage({ is_improving: true }));
  const both = makePage({ notes: [task("i1", "Send Q&A"), task("i2", "Call Ravi")] });
  receive({
    type: "improved",
    id: "c1",
    page: both,
    problem: "",
    summary: "Added 1 note.",
    changed: ["i2"],
  });
  fireEvent.click(button("Show"));
  expect(document.querySelector("mark.f")?.textContent).toBe("Call Ravi");
  answers.rewrite = () => ({ page: makePage() });
  await edit(notes()[1], "");
  expect(notes()).toHaveLength(1);
});

test("what one call's full pass changed is not said about another page", async () => {
  await openPage();
  receive({
    type: "improved",
    id: "x",
    page: makePage({ id: "x" }),
    problem: "",
    summary: "Added 2 notes.",
    changed: [],
  });
  expect(text()).not.toContain("Added 2 notes.");
});

test("the first note of a page can be typed, and the button comes back", async () => {
  await openPage(makePage({ notes: [] }));
  fireEvent.click(button("Add a note"));
  const empty = screen.getByLabelText("New note");
  expect(document.activeElement).toBe(empty);
  answers.add_note = () => ({ page: makePage({ notes: [task("i1", "Call Ravi")] }) });
  await edit(empty, "Call Ravi");
  expect(asked("add_note")).toEqual([["c1", "Call Ravi"]]);
  expect(text().match(/Call Ravi/g)).toHaveLength(1);
  fireEvent.click(button("Add a note"));
  await edit(screen.getByLabelText("New note"), "");
  expect(asked("add_note")).toHaveLength(1);
  button("Add a note");
});

test("a page is deleted only after a second press", async () => {
  await openPage();
  fireEvent.click(button("Delete"));
  expect(asked("delete")).toHaveLength(0);
  fireEvent.click(button("Move to the recycle bin?"));
  await waitFor(() => expect(asked("delete")).toEqual([["c1"]]));
});

const point = (
  el: Element,
  type: "pointerDown" | "pointerMove" | "pointerUp",
  x: number,
  y = 0,
) =>
  fireEvent(el, new MouseEvent(type.toLowerCase(), { bubbles: true, clientX: x, clientY: y }));
const box = (id: string) => document.querySelector(`.node[data-node=${id}]`)!;

test("a box is chosen with a click, renamed in the line, and removed", async () => {
  await openPage(makePage({ blocks: [FLOW] }));
  const pay = box("n2");
  point(pay, "pointerDown", 10);
  point(pay, "pointerUp", 12);
  expect(box("n2")).toBe(pay); // the same element, so that the click still finds it
  fireEvent.click(pay);
  expect(pay.classList.contains("on")).toBe(true);
  expect(say().value).toBe("Pay");
  answers.rename_node = () => ({ page: makePage({ blocks: [FLOW] }) });
  fireEvent.change(say(), { target: { value: "Pay now" } });
  fireEvent.keyDown(say(), { key: "Enter" });
  await waitFor(() => expect(asked("rename_node")).toEqual([["c1", "b1", "n2", "Pay now"]]));
  await waitFor(() => expect(say().value).toBe(""));
  point(box("n1"), "pointerDown", 10);
  point(box("n1"), "pointerUp", 10);
  fireEvent.click(button("Remove"));
  await waitFor(() => expect(asked("remove_node")).toEqual([["c1", "b1", "n1"]]));
});

test("a box is dragged from where it was, and goes back when that fails", async () => {
  const moved = structuredClone(FLOW);
  Object.assign(moved.nodes[1], { moved_x: 5, moved_y: 5 });
  await openPage(makePage({ blocks: [moved] }));
  const before = box("n2").outerHTML;
  answers.move_node = () => ({ error: "Try again." });
  point(box("n2"), "pointerDown", 100, 100);
  point(document.body, "pointerMove", 140, 120);
  expect(box("n2").outerHTML).not.toBe(before);
  point(document.body, "pointerUp", 140, 120);
  await waitFor(() => expect(asked("move_node")).toEqual([["c1", "b1", "n2", 45, 25]]));
  await waitFor(() => expect(box("n2").outerHTML).toBe(before));
});

test("a request about a block changes that block, and its words come back on a failure", async () => {
  await openPage(makePage({ blocks: [FLOW] }));
  fireEvent.click(document.querySelector(".blk h3")!);
  fireEvent.change(say(), { target: { value: "add a step" } });
  fireEvent.click(button("Enter"));
  await waitFor(() => expect(asked("ask")).toEqual([["c1", "add a step", "b1"]]));
  receive({ type: "ask_failed", error: "That did not work." });
  expect(say().value).toBe("add a step");
});

test("only the setting that was changed is saved", async () => {
  await openStart();
  fireEvent.click(button("Settings"));
  const name = await screen.findByRole("textbox", { name: "Your name" });
  expect(name).toHaveProperty("disabled", false);
  fireEvent.change(name, { target: { value: "Priya" } });
  await waitFor(() => expect(asked("save_settings")).toEqual([[{ YOUR_NAME: "Priya" }, null]]));
});

test("a setting that this run fixes says so", async () => {
  answers.settings_page = () => ({ ...SETTINGS, locked: ["SUMMARY_MODEL"] });
  await openStart();
  fireEvent.click(button("Settings"));
  const model = await screen.findByRole("textbox", { name: /Model Set by an environment/ });
  expect(model).toHaveProperty("disabled", true);
});

test("the first start saves what is changed, and ends also when nothing was", async () => {
  answers.settings_page = () => ({ ...SETTINGS, needs_setup: true });
  render(<App />);
  fireEvent.change(await screen.findByRole("textbox"), { target: { value: "Priya" } });
  fireEvent.submit(document.querySelector("form")!);
  await screen.findByRole("heading", { name: "Who writes the notes" });
  expect(asked("save_settings")).toEqual([[{ YOUR_NAME: "Priya" }, null]]);
  fireEvent.click(button("Next"));
  fireEvent.click(button("Done"));
  await screen.findByRole("button", { name: "Start" });
  expect(asked("save_settings")).toHaveLength(2);
});

test("a key is saved by itself, and an empty field keeps the one that is there", async () => {
  await openStart();
  fireEvent.click(button("Settings"));
  const key = await screen.findByLabelText("API key");
  fireEvent.change(key, { target: { value: "hush" } });
  await waitFor(() => expect(asked("save_settings")).toEqual([[{}, "hush"]]));
  fireEvent.change(key, { target: { value: "" } });
  expect(asked("save_settings")).toHaveLength(1);
});

test("each time you speak adds to the line, and Stop keeps what was there", async () => {
  await openPage();
  const words = ["Make a table.", "Make a table with prices."];
  answers.heard = () => ({ text: words.shift() ?? "" });
  const hold = async () => {
    fireEvent.pointerDown(button("Speak"));
    await act(() => new Promise((done) => setTimeout(done, 450)));
    fireEvent.pointerUp(document.body);
  };
  await hold();
  await waitFor(() => expect(say().value).toBe("Make a table."));
  await hold();
  await waitFor(() => expect(say().value).toBe("Make a table with prices."));
  expect(asked("heard")).toEqual([[""], ["Make a table."]]);
  answers.heard = () => new Promise(() => {});
  await hold();
  fireEvent.click(await screen.findByRole("button", { name: "Stop" }));
  expect(say().value).toBe("Make a table with prices.");
  expect(asked("ask")).toHaveLength(0);
});

test("a call that ends shows its page, and a new one takes over the window", async () => {
  await openCall();
  answers.call_state = () => ({ call: null });
  receive({ type: "call", problem: "Recording of your microphone stopped." });
  await screen.findByRole("button", { name: "Delete" });
  screen.getByText("Recording of your microphone stopped.");
  const next = makePage({ id: "c2", is_live: true });
  answers.call_state = () => ({ call: { app: "Teams", seconds: 0 }, page: next });
  receive({ type: "call", problem: "" });
  await screen.findByRole("button", { name: /Recording Teams/ });
});

test("the keyboard moves between notes, ticks and explains them, and undoes", async () => {
  await openPage(makePage({ notes: [task("i1", "One"), task("i2", "Two")], can_undo: true }));
  fireEvent.keyDown(document.body, { key: "ArrowDown" });
  fireEvent.keyDown(document.body, { key: "ArrowDown" });
  fireEvent.keyDown(document.body, { key: "w" });
  expect(document.querySelector(".src")?.textContent).toBe("MeI send it today");
  fireEvent.keyDown(document.body, { key: " " });
  await waitFor(() => expect(asked("tick")).toEqual([["c1", "i2", true]]));
  fireEvent.keyDown(say(), { key: "z", ctrlKey: true });
  expect(asked("undo")).toHaveLength(0); // it undoes what was typed there
  fireEvent.keyDown(document.body, { key: "z", ctrlKey: true });
  await waitFor(() => expect(asked("undo")).toEqual([["c1"]]));
});

test("switching to Personal shows its own list, and nothing of Work", async () => {
  answers.open_tasks = () => ({
    mine: [
      { page: "c1", note: "i1", text: "Send it", deadline: "", heading: "Launch", day: "" },
    ],
    theirs: [],
    older: 0,
  });
  await openStart();
  await screen.findByText("Send it");
  answers.switch_mode = () => ({ mode: "personal" });
  answers.pages = () => ({ pages: [] });
  answers.open_tasks = () => ({
    mine: [{ page: "p1", note: "i1", text: "Rust", deadline: "", heading: "Rust", day: "" }],
    theirs: [],
    older: 0,
  });
  fireEvent.click(button("Personal"));
  await screen.findByText("To learn");
  await screen.findByRole("button", { name: "Rust" });
  expect(asked("switch_mode")).toEqual([["personal"]]);
  expect(screen.queryByText("Send it")).toBeNull();
  expect(screen.queryByText("Launch")).toBeNull();
  expect(button("Personal").getAttribute("aria-pressed")).toBe("true");
});

test("a topic is added once, and stays in the field if that fails", async () => {
  answers.current_mode = () => ({ mode: "personal" });
  await openStart();
  const field = screen.getByRole("textbox", { name: "Add something to learn" });
  answers.add_topic = () => ({ error: "Windows could not write a file." });
  fireEvent.change(field, { target: { value: "Closures" } });
  fireEvent.keyDown(field, { key: "Enter" });
  await screen.findByText("Windows could not write a file.");
  expect(field).toHaveProperty("value", "Closures");
  answers.add_topic = () => ({});
  fireEvent.keyDown(field, { key: "Enter" });
  await waitFor(() => expect(field).toHaveProperty("value", ""));
  expect(asked("add_topic")).toEqual([["Closures"], ["Closures"]]);
  expect(asked("start_call")).toHaveLength(0);
});

test("a personal page without a lesson takes ideas and things to learn", async () => {
  const page = makePage({ mode: "personal", is_call: false, notes: [] });
  answers.add_task = () => ({ page });
  await openPage(page);
  fireEvent.click(button("Add something to learn"));
  await edit(screen.getByLabelText("New note"), "Read about send");
  expect(asked("add_task")).toEqual([["c1", "Read about send"]]);
  fireEvent.click(await screen.findByRole("button", { name: "Add an idea" }));
  await edit(screen.getByLabelText("New note"), "Yield: pauses");
  expect(asked("add_note")).toEqual([["c1", "Yield: pauses"]]);
});

test("a page is moved once, and the list is shown", async () => {
  await openPage();
  let finish = (_: Record<string, never>) => {};
  answers.move_page = () =>
    new Promise<Record<string, never>>((done) => {
      finish = done;
    });
  fireEvent.click(button("Move to Personal"));
  fireEvent.click(button("Move to Personal"));
  await act(async () => finish({}));
  await screen.findByText("Moved to Personal");
  await screen.findByRole("button", { name: "Start" });
  expect(asked("move_page")).toEqual([["c1", "personal"]]);
});

test("a copied or refused page stays open", async () => {
  answers.current_mode = () => ({ mode: "personal" });
  await openPage(makePage({ mode: "personal" }));
  answers.copy_page = () => ({});
  fireEvent.click(button("Copy to Work"));
  await screen.findByText("Copied to Work");
  expect(asked("copy_page")).toEqual([["c1", "work"]]);
  answers.move_page = () => ({ error: "Wait until the notes are ready." });
  fireEvent.click(button("Move to Work"));
  await screen.findByText("Wait until the notes are ready.");
  expect(text()).toContain("Send Q&A");
});

test("a topic that was moved to Work still shows its notes", async () => {
  await openPage(makePage({ is_call: false }));
  expect(notes().map((note) => note.textContent)).toEqual(["Send Q&A"]);
});
