/** The window with a pretend Python. Every test does what a user does, and looks at what the
 * user sees or what Python is asked. All words are made up. */
import {
  act,
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
  within,
} from "@testing-library/react";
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
const listedTask = (page: string, words: string, heading = words, is_pinned = false) => ({
  key: `${page} i1`,
  page,
  note: "i1",
  text: words,
  deadline: "",
  heading,
  day: "",
  is_pinned,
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
  can_redo: false,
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
    pages: () => ({
      pages: [{ id: "c1", day: "Today", heading: "Launch", about: "", is_pinned: false }],
    }),
    open_tasks: () => ({ mine: [], theirs: [], older: 0 }),
    open: () => ({ page: makePage() }),
    work: () => ({ work: [] }),
    notch_place: () => ({ place: "bottom" }),
    move_notch: () => ({ place: "bottom" }),
    ask: () => ({}),
    ask_all: () => ({ id: "q1" }),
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
  document.elementFromPoint = () => null;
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
  fireEvent.click(button(/^Today.*Launch/));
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
  receive({
    type: "ask_failed",
    id: "c1",
    is_question: false,
    heading: "Launch",
    error: "That did not work.",
  });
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
    mine: [listedTask("c1", "Send it", "Launch")],
    theirs: [],
    older: 0,
  });
  await openStart();
  await screen.findByText("Send it");
  answers.switch_mode = () => ({ mode: "personal" });
  answers.pages = () => ({ pages: [] });
  answers.open_tasks = () => ({
    mine: [listedTask("p1", "Rust")],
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

/** Four things to learn, of which the first two are pinned. */
async function openToLearn() {
  answers.current_mode = () => ({ mode: "personal" });
  answers.open_tasks = () => ({
    mine: [
      listedTask("p1", "Evals", "", true),
      listedTask("p2", "Chunking", "", true),
      listedTask("p3", "Python"),
      listedTask("p4", "Cloud"),
    ],
    theirs: [],
    older: 0,
  });
  await openStart();
  await screen.findByText("Cloud");
}

/** Drag a row by its dots, and let go over the upper half of another one. */
function dragAbove(words: string, target: string) {
  const row = screen.getByText(target).closest<HTMLElement>("[data-key]")!;
  row.getBoundingClientRect = () => new DOMRect(0, 100, 500, 40);
  document.elementFromPoint = () => row;
  point(button(`Move ${words}`), "pointerDown", 10, 10);
  point(document.body, "pointerMove", 10, 105);
  const isOffered = row.dataset.drop === "before";
  point(document.body, "pointerUp", 10, 105);
  return isOffered;
}

test("a row on the home page is dragged, and never across the line below the pins", async () => {
  await openToLearn();
  expect(dragAbove("Cloud", "Evals")).toBe(false);
  expect(dragAbove("Cloud", "Chunking")).toBe(false);
  expect(dragAbove("Evals", "Cloud")).toBe(false);
  expect(asked("move_at_home")).toEqual([]);
  expect(dragAbove("Cloud", "Python")).toBe(true);
  expect(dragAbove("Chunking", "Evals")).toBe(true);
  await waitFor(() =>
    expect(asked("move_at_home")).toEqual([
      ["mine", "p4 i1", "p3 i1"],
      ["mine", "p2 i1", "p1 i1"],
    ]),
  );
  fireEvent.click(await screen.findByRole("button", { name: "Undo" }));
  await waitFor(() => expect(asked("undo_at_home")).toHaveLength(1));
});

test("a row on the home page is moved with the keyboard, and pinned", async () => {
  await openToLearn();
  fireEvent.keyDown(button("Move Python"), { key: "ArrowUp" }); // the pins are above it
  fireEvent.keyDown(button("Move Chunking"), { key: "ArrowDown" });
  fireEvent.keyDown(button("Move Python"), { key: "ArrowDown" });
  await waitFor(() => expect(asked("move_at_home")).toEqual([["mine", "p3 i1", null]]));
  expect(button("Pin Evals").getAttribute("aria-pressed")).toBe("true");
  fireEvent.click(button("Pin Evals"));
  fireEvent.click(button("Pin Cloud"));
  await waitFor(() =>
    expect(asked("pin_at_home")).toEqual([
      ["mine", "p1 i1", false],
      ["mine", "p4 i1", true],
    ]),
  );
  expect(asked("open")).toEqual([]); // pressing these never opens the page
});

test("earlier notes can be arranged too, but not what a search found", async () => {
  await openStart();
  fireEvent.click(button("Pin Launch"));
  await waitFor(() => expect(asked("pin_at_home")).toEqual([["pages", "c1", true]]));
  answers.search = () => ({
    hits: [],
    pages: [{ id: "c1", day: "", heading: "Launch", about: "", is_pinned: false }],
  });
  const field = screen.getByRole("searchbox", { name: "Find in earlier notes" });
  fireEvent.change(field, { target: { value: "lau" } });
  expect(screen.queryByRole("button", { name: "Pin Launch" })).toBeNull();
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

/** Open a second note from the list, so that both have a tab. */
async function openTwo() {
  const second = makePage({ id: "c2", title: "Hiring", heading: "Hiring" });
  answers.pages = () => ({
    pages: [
      { id: "c1", day: "Today", heading: "Launch", about: "", is_pinned: false },
      { id: "c2", day: "Today", heading: "Hiring", about: "", is_pinned: false },
    ],
  });
  answers.open = (id) => ({ page: id === "c2" ? second : makePage() });
  await openStart();
  fireEvent.click(button(/^Today.*Launch/));
  await screen.findByRole("button", { name: "Delete" });
  fireEvent.click(button("All notes"));
  fireEvent.click(await screen.findByRole("button", { name: /^Today.*Hiring/ }));
  await waitFor(() => expect(document.querySelector("h1")?.textContent).toBe("Hiring"));
}
const title = () => document.querySelector("h1")?.textContent;

test("each open note keeps what is typed in its line, and Back goes the way that was gone", async () => {
  await openTwo();
  fireEvent.change(say(), { target: { value: "for hiring" } });
  fireEvent.click(button("Show Launch"));
  await waitFor(() => expect(title()).toBe("Launch"));
  expect(say().value).toBe("");
  fireEvent.click(button("Back"));
  await waitFor(() => expect(title()).toBe("Hiring"));
  expect(say().value).toBe("for hiring");
  fireEvent.keyDown(document.body, { key: "ArrowLeft", altKey: true });
  await screen.findByRole("button", { name: "Start" });
});

test("a closed note leaves the next one open, and the last one shows the list", async () => {
  await openTwo();
  fireEvent.click(button("Close Hiring"));
  await waitFor(() => expect(title()).toBe("Launch"));
  expect(screen.queryByRole("button", { name: "Show Hiring" })).toBeNull();
  fireEvent.keyDown(document.body, { key: "w", ctrlKey: true });
  await screen.findByRole("button", { name: "Start" });
  expect(document.querySelector("#tabs")).toBeNull();
});

test("one request goes to every chosen note, and each answer to its own", async () => {
  await openTwo();
  fireEvent.click(button("This note"));
  fireEvent.click(button("Several"));
  fireEvent.click(await screen.findByRole("checkbox", { name: /Launch/ }));
  expect(screen.getByRole("checkbox", { name: /Hiring/ }).getAttribute("aria-checked")).toBe(
    "true",
  );
  fireEvent.change(say(), { target: { value: "make a table" } });
  fireEvent.click(button("Enter"));
  await waitFor(() =>
    expect(asked("ask")).toEqual([
      ["c2", "make a table", null],
      ["c1", "make a table", null],
    ]),
  );
  receive({
    type: "asked",
    id: "c1",
    is_question: false,
    changed: "b1",
    notes: [],
    page: makePage({ blocks: [FLOW] }),
  });
  expect(title()).toBe("Hiring"); // the user is not taken away from this note
  expect(button("Show Launch, changed")).toBeTruthy();
  receive({
    type: "ask_failed",
    id: "c2",
    is_question: false,
    heading: "Hiring",
    error: "That did not work.",
  });
  fireEvent.click(button("This note"));
  expect(say().value).toBe("");
});

test("a question about all notes opens its answer, and its words come back if it fails", async () => {
  await openStart();
  fireEvent.change(say(), { target: { value: "What did we decide?" } });
  fireEvent.keyDown(say(), { key: "Enter" });
  await waitFor(() => expect(asked("ask_all")).toEqual([["What did we decide?", null]]));
  receive({
    type: "ask_failed",
    id: "q1",
    is_question: true,
    heading: "What",
    error: "The model is not answering.",
  });
  expect(say().value).toBe("What did we decide?");
  fireEvent.keyDown(say(), { key: "Enter" });
  await waitFor(() => expect(asked("ask_all")).toHaveLength(2));
  const page = makePage({ id: "q1", title: "What did we decide?", is_call: false, notes: [] });
  receive({ type: "asked", id: "q1", is_question: true, changed: null, notes: [], page });
  await waitFor(() => expect(title()).toBe("What did we decide?"));
});

test("a request that changes notes marks them and offers Undo", async () => {
  const before = [task("i1", "One")];
  const after = [...before, task("i2", "Learn joins")];
  answers.undo = () => ({ page: makePage({ notes: before }) });
  await openPage(makePage({ notes: before }));
  fireEvent.change(say(), { target: { value: "add joins to learning" } });
  fireEvent.click(button("Enter"));
  await waitFor(() => expect(asked("ask")).toEqual([["c1", "add joins to learning", null]]));
  receive({
    type: "asked",
    id: "c1",
    is_question: false,
    changed: null,
    notes: ["i2"],
    page: makePage({ notes: after }),
  });
  expect(say().value).toBe("");
  expect(screen.getByText("Learn joins").closest("mark")).toBeTruthy();
  expect(screen.getByText("One").closest("mark")).toBeNull();
  const toast = screen.getByText("Notes changed").parentElement!;
  fireEvent.click(within(toast).getByRole("button", { name: "Undo" }));
  await waitFor(() => expect(screen.queryByText("Learn joins")).toBeNull());
  expect(asked("undo")).toHaveLength(1);
});

test("the list that a request changes is locked until it is done, and the others are not", async () => {
  const other: NoteView = { ...task("i2", "Ours"), group: "Decided" };
  await openPage(makePage({ can_undo: true, notes: [task("i1", "One"), other] }));
  const running = { id: "c1", kind: "request" as const, mode: "work" as const, heading: "" };
  const work = { ...running, text: "add to it", block: null, groups: ["For me", "For Asha"] };
  receive({ type: "work", work: [work] });
  const cardOf = (words: string) => screen.getByText(words).closest(".card");
  expect(cardOf("One")?.hasAttribute("inert")).toBe(true);
  expect(cardOf("Ours")?.hasAttribute("inert")).toBe(false);
  expect(screen.getAllByText("Updating")).toHaveLength(2);
  screen.getByText("Writing"); // the other list is still empty
  fireEvent.keyDown(document.body, { key: "ArrowDown" });
  fireEvent.keyDown(document.body, { key: " " });
  fireEvent.keyDown(document.body, { key: "ArrowDown", altKey: true });
  fireEvent.keyDown(document.body, { key: "z", ctrlKey: true });
  await screen.findByText(/This note is being updated/);
  expect([...asked("tick"), ...asked("move_note"), ...asked("undo")]).toEqual([]);
  receive({ type: "work", work: [] });
  expect(screen.queryByText("Updating")).toBeNull();
  fireEvent.keyDown(document.body, { key: " " });
  await waitFor(() => expect(asked("tick")).toEqual([["c1", "i1", true]]));
});

test("only the block that a request changes is locked", async () => {
  await openPage(makePage({ blocks: [FLOW, { ...FLOW, id: "b2", title: "Other" }] }));
  const work = { id: "c1", mode: "work" as const, heading: "", text: "x", groups: [] };
  const isInert = (id: string) =>
    document.querySelector(`[data-b="${id}"]`)?.hasAttribute("inert");
  receive({ type: "work", work: [{ ...work, kind: "request", block: "b1" }] });
  expect([isInert("b1"), isInert("b2")]).toEqual([true, false]);
  receive({ type: "work", work: [{ ...work, id: "c2", kind: "request", block: "b1" }] });
  expect(isInert("b1")).toBe(false); // that is another note
});

test("what runs is listed, and one of them can be stopped", async () => {
  await openStart();
  const running = {
    kind: "request" as const,
    mode: "work" as const,
    text: "a table",
    block: null,
    groups: [],
  };
  receive({
    type: "work",
    work: [
      { ...running, id: "c1", heading: "Launch" },
      { ...running, id: "c2", heading: "Hiring" },
    ],
  });
  fireEvent.click(button(/2 running/));
  fireEvent.click(button("Stop Hiring"));
  await waitFor(() => expect(asked("stop_ask")).toEqual([["c2"]]));
  receive({ type: "work", work: [] });
  screen.getByText("Nothing is running.");
});

test("a note is moved with the keyboard, inside its section and into the next", async () => {
  const notes = [task("i1", "One"), task("i2", "Two")];
  answers.move_note = () => ({ page: makePage({ notes }) });
  await openPage(makePage({ notes }));
  fireEvent.keyDown(button("Move One"), { key: "ArrowDown" });
  await waitFor(() => expect(asked("move_note")).toEqual([["c1", "i1", "For me", null]]));
  fireEvent.keyDown(button("Move Two"), { key: "ArrowUp" });
  await waitFor(() => expect(asked("move_note")[1]).toEqual(["c1", "i2", "For me", "i1"]));
  fireEvent.keyDown(button("Move Two"), { key: "ArrowDown" });
  await waitFor(() => expect(asked("move_note")[2]).toEqual(["c1", "i2", "For Asha", null]));
  fireEvent.keyDown(button("Move One"), { key: "ArrowUp" });
  await act(async () => {});
  expect(asked("move_note")).toHaveLength(3); // it is the first already
});

test("a note is dragged into an empty section, and Escape gives up", async () => {
  await openPage(makePage({ notes: [task("i1", "One"), task("i2", "Two")] }));
  const drag = (name: string) => {
    point(button("Move One"), "pointerDown", 10, 10);
    point(document.body, "pointerMove", 40, 40);
    const section = document.querySelector<HTMLElement>(`[data-group="${name}"]`)!;
    document.elementFromPoint = () => section.querySelector("p, .it");
    point(document.body, "pointerMove", 50, 50);
  };
  drag("Decided");
  fireEvent.keyDown(document.body, { key: "Escape" });
  point(document.body, "pointerUp", 50, 50);
  expect(asked("move_note")).toHaveLength(0);
  expect(document.querySelector(".drag-copy")).toBeNull();
  drag("Decided");
  point(document.body, "pointerUp", 50, 50);
  await waitFor(() => expect(asked("move_note")).toEqual([["c1", "i1", "Decided", null]]));
  await screen.findByText("Moved to Decided");
});

test("a removed note can be brought back from the message", async () => {
  await openPage();
  answers.remove_note = () => ({ page: makePage({ notes: [], can_undo: true }) });
  answers.undo = () => ({ page: makePage({ can_redo: true }) });
  fireEvent.click(button("Remove note: Send Q&A"));
  await waitFor(() => expect(notes()).toHaveLength(0));
  fireEvent.click(document.querySelector("#toast button")!);
  await waitFor(() => expect(notes()).toHaveLength(1));
  answers.redo = () => ({ page: makePage({ notes: [], can_undo: true }) });
  fireEvent.keyDown(document.body, { key: "y", ctrlKey: true });
  await waitFor(() => expect(asked("redo")).toEqual([["c1"]]));
});

test("the message stops offering Undo once something else is changed", async () => {
  await openPage();
  answers.remove_note = () => ({ page: makePage({ notes: [], can_undo: true }) });
  fireEvent.click(button("Remove note: Send Q&A"));
  await waitFor(() => expect(document.querySelector("#toast button")).not.toBeNull());
  fireEvent.keyDown(document.body, { key: "z", ctrlKey: true });
  expect(document.querySelector("#toast button")).toBeNull();
  await waitFor(() => expect(asked("undo")).toHaveLength(1));
});

test("sections and tables move, and stay inside the page", async () => {
  const decided: NoteView = {
    id: "i2",
    group: "Decided",
    content: { kind: "decision", text: "Go" },
    quotes: [],
  };
  const page = makePage({
    notes: [task("i1", "One"), decided],
    blocks: [FLOW, { ...FLOW, id: "b2", title: "Second" }],
  });
  answers.move_section = answers.move_block = () => ({ page });
  await openPage(page);
  expect(button("Move the section For me up")).toHaveProperty("disabled", true);
  fireEvent.click(button("Move the section Decided up"));
  await waitFor(() => expect(asked("move_section")).toEqual([["c1", "Decided", "For me"]]));
  fireEvent.keyDown(button("Move Flow"), { key: "ArrowDown" });
  await waitFor(() => expect(asked("move_block")).toEqual([["c1", "b1", null]]));
});

test("the line can be put elsewhere by dragging and with the arrow keys", async () => {
  await openPage();
  const place = () => document.querySelector<HTMLElement>("#line")!.dataset.place;
  expect(place()).toBe("bottom");
  fireEvent.keyDown(button("Move this bar"), { key: "ArrowRight" });
  expect(place()).toBe("bottom-right");
  point(button("Move this bar"), "pointerDown", 900, 700);
  point(document.body, "pointerMove", 30, 20);
  point(document.body, "pointerUp", 30, 20);
  expect(place()).toBe("top-left");
  expect(asked("move_notch")).toEqual([["bottom-right"], ["top-left"]]);
  fireEvent.doubleClick(button("Move this bar"));
  expect(place()).toBe("bottom");
});

test("speaking goes on in the note where it began, when another one is shown", async () => {
  await openTwo();
  answers.heard = () => ({ text: "for hiring" });
  fireEvent.pointerDown(button("Speak"));
  await act(async () => {});
  fireEvent.click(button("Show Launch"));
  await waitFor(() => expect(title()).toBe("Launch"));
  await act(() => new Promise((done) => setTimeout(done, 450)));
  fireEvent.pointerUp(document.body);
  await waitFor(() => expect(asked("heard")).toHaveLength(1));
  expect(say().value).toBe("");
  fireEvent.click(button("Show Hiring"));
  await waitFor(() => expect(say().value).toBe("for hiring"));
});
