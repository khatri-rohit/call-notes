"use strict";
/* What the window shows now, and the parts that every page shares. Python decides, this draws.
   Text from people or the model reaches the page only through esc() or textContent. */
const $ = (q, e = document) => e.querySelector(q),
    $$ = (q, e = document) => [...e.querySelectorAll(q)];
const ESCAPES = {
    "&": "&amp;",
    "<": "&lt;",
    ">": "&gt;",
    '"': "&quot;",
    "'": "&#39;",
};
const esc = (text) => String(text ?? "").replace(/[&<>"']/g, (c) => ESCAPES[c]);
const calm = matchMedia("(prefers-reduced-motion:reduce)");
const main = $("main"),
    root = $("#p"),
    bar = $("#line");

/* What the line at the bottom does. It is exactly one of these at a time:
   {kind: "ready"}
   {kind: "listening", end: "hold" | "click", started}   started: whether the microphone opened
   {kind: "transcribing"}
   {kind: "asking", text, target, old}                   target, old: the block that changes */
const READY = { kind: "ready" };

const s = {
    view: "", // 'start' or 'page'
    start: null, // what can be recorded
    pages: [],
    search: "",
    page: null, // the open page, as Python describes it
    call: null, // {id, app, begun} while a call is recorded, as Python says
    talk: false, // the conversation instead of the notes
    open: null, // the note whose Why? is open
    fresh: new Set(), // notes that were just marked
    sel: null,
    node: null, // the chosen block, and the box in it
    changed: null, // {id, old}: the block that a request just changed
    line: READY,
    draft: "", // the text in the line. It stays while you speak, wait or point at a block
    trouble: "", // what is wrong with the recording
    caption: null, // {speaker, text} of what is said now, for a few seconds
    status: "", // lasting line/notes problem from Python
    pass: "", // what the full recording changed
    tasks: { mine: [], theirs: [], older: 0 },
    hits: [],
    looking: false, // start page while a call still runs
    settings: null,
    setupStep: 0,
    adding: null, // text of a note being typed during a call
    noteAt: -1, // which note Up/Down has chosen, or -1
    passIds: [],
};

/* Ask Python. A problem is shown, and the answer is then null. */
async function api(name, ...args) {
    let answer;
    try {
        answer = await window.pywebview.api[name](...args);
    } catch {
        answer = { error: "That did not work. Try again." };
    }
    if (answer.error) {
        toast(answer.error, 7000);
        return null;
    }
    return answer;
}

let toastTimer;
function toast(text, time = 2800) {
    $("#toast").textContent = text;
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => {
        $("#toast").textContent = "";
    }, time);
}

const mmss = (seconds) => {
    const t = Math.max(0, Math.floor(seconds)),
        h = Math.floor(t / 3600),
        two = (n) => String(n).padStart(2, "0");
    return h
        ? `${h}:${two(Math.floor(t / 60) % 60)}:${two(t % 60)}`
        : `${Math.floor(t / 60)}:${two(t % 60)}`;
};
const elapsed = () => (s.call ? (Date.now() - s.call.begun) / 1000 : 0);
const isLive = () => !!s.page?.is_live;

/* ---------- the three parts of the window ---------- */
function drawHeader() {
    const h = $("header .wrap"),
        p = s.page;
    if (s.view === "setup") {
        h.innerHTML = "<b>call-notes</b>";
        return;
    }
    if (s.view === "settings") {
        h.innerHTML =
            '<button id="back">All notes</button><span class="push"></span>';
        return;
    }
    if (s.view === "start") {
        h.innerHTML =
            `<b>call-notes</b><span class="push"></span>` +
            (s.call
                ? '<button id="to-call">Back to the call</button>'
                : '<button id="settings">Settings</button><button id="blank">New page</button>');
        return;
    }
    const fold = p.is_call
        ? `<div class="fold push" role="group" aria-label="View">
    <button data-fold="" aria-pressed="${!s.talk}">Notes</button>
    <button data-fold="1" aria-pressed="${s.talk}">Conversation</button></div>`
        : '<span class="push"></span>';
    h.innerHTML =
        `<button id="back">All notes</button>${fold}` +
        (p.can_undo && !isLive() && p.state === "page"
            ? '<button id="undo">Undo</button>'
            : "") +
        (isLive() || (p.state !== "page" && p.state !== "text")
            ? ""
            : '<button id="copy">Copy</button>');
}

function draw() {
    drawHeader();
    if (s.view === "setup") drawSetup();
    else if (s.view === "settings") drawSettings();
    else if (s.view === "start") drawStart();
    else drawPage();
    drawLine();
}

/* Draw again without moving what the user looks at. */
function redraw() {
    const y = main.scrollTop;
    draw();
    main.scrollTop = y;
}

function openPage(page, more = {}) {
    Object.assign(
        s,
        {
            view: "page",
            page,
            talk: false,
            open: null,
            sel: null,
            node: null,
            changed: null,
            line: READY,
            draft: "",
            fresh: new Set(),
        },
        more,
    );
    draw();
    main.scrollTo({ top: 0, behavior: "instant" });
}

async function openStart() {
    Object.assign(s, { view: "start", page: null, sel: null, node: null });
    await Promise.all([loadStart(), loadPages(), loadTasks()]);
    if (s.view === "start") {
        draw();
        main.scrollTop = 0;
    }
}

async function markNow() {
    if (!isLive()) return;
    const a = await api("mark", s.page.id);
    if (a?.page) {
        s.page = a.page;
        s.fresh = new Set(a.page.notes.slice(-1).map((n) => n.id));
        body();
        const b = $("#mark");
        if (b) {
            b.classList.add("on");
            setTimeout(() => b.classList.remove("on"), 500);
        }
    }
}

function highlight(text) {
    const bits = (s.search || "")
        .trim()
        .split(/\s+/)
        .filter(Boolean)
        .map((word) => word.replace(/[.*+?^${}()|[\]\\]/g, "\\$&"));
    if (!bits.length) return esc(text);
    return esc(text).replace(
        new RegExp(`(${bits.join("|")})`, "gi"),
        "<mark>$1</mark>",
    );
}

async function addTyped(text) {
    const words = text.trim();
    s.adding = null;
    if (!words || !isLive()) return drawLiveLine();
    const a = await api("add_note", s.page.id, words);
    if (a?.page) {
        s.page = a.page;
        body();
    }
    drawLiveLine();
}

function moveNotes(e) {
    const notes = s.page?.notes;
    if (s.talk || !notes?.length) return false;
    if (e.key === "ArrowDown" || e.key === "ArrowUp") {
        e.preventDefault();
        const dir = e.key === "ArrowDown" ? 1 : -1;
        s.noteAt = Math.max(
            0,
            Math.min(notes.length - 1, (s.noteAt < 0 ? 0 : s.noteAt) + dir),
        );
        const id = notes[s.noteAt].id;
        $$(".it[data-n]").forEach((n) =>
            n.classList.toggle("at", n.dataset.n === id),
        );
        $(`.it[data-n="${CSS.escape(id)}"]`)?.scrollIntoView({
            block: "nearest",
        });
        return true;
    }
    if (s.noteAt < 0) return false;
    const n = notes[s.noteAt];
    if (e.key === " " && n.content.kind === "task") {
        e.preventDefault();
        change("tick", n.id, !n.content.done);
        return true;
    }
    if (e.key.toLowerCase() === "w") {
        e.preventDefault();
        s.open = s.open === n.id ? null : n.id;
        body();
        return true;
    }
    return false;
}

/* ---------- what Python reports by itself ---------- */
function receive(event) {
    const isOpen = s.page && event.page && s.page.id === event.page.id;
    switch (event.type) {
        case "line":
            return hearLine(event.line);
        case "hearing":
            return hear(event);
        case "notes":
            if (s.call) {
                s.livePage = event.page;
                if (isLive()) hearNotes(event);
            }
            return;
        case "status":
            s.status = event.reason || "";
            if (isLive()) drawCaption();
            return;
        case "work":
            return; // this window asks for one thing at a time, so it has no list of them
        case "asked":
        case "ask_failed":
            return hearAsked(event);
        case "trouble":
            return showTrouble(event);
        case "switched":
            return hearSwitch(event.text);
        case "stage":
            if (s.call) {
                s.stage = event.text;
                drawCaption();
            }
            return;
        case "progress":
            if (s.page?.id === event.id) {
                s.page.progress = event.text;
                drawState();
            }
            return;
        case "improved":
            // Why the call ended may still be shown, and must not be lost.
            if (event.problem)
                toast(
                    `${$("#toast").textContent} ${event.problem}`.trim(),
                    9000,
                );
            if (event.summary) s.pass = event.summary;
            if (event.changed) s.passIds = event.changed;
            if (
                isOpen &&
                !isWaiting() &&
                !document.activeElement?.isContentEditable
            ) {
                s.page = event.page;
                redraw();
            } else if (isOpen) {
                s.page.is_improving = false;
                s.waiting = event.page;
                drawState();
            }
            if (s.view === "start") loadPages().then(drawPast);
            return;
        case "call":
            return followCall(event.problem);
        case "problem":
            return toast(event.text, 9000);
    }
}

/* ---------- clicks and keys that work everywhere ---------- */
addEventListener("click", async (e) => {
    const on = (q) => e.target.closest(q);
    if (!on("#now") && !on("#using")) using(false);
    switch (on("button")?.id) {
        case "start":
            return startCall();
        case "settings":
            return openSettings();
        case "setup-next":
            return s.setupStep < 2
                ? saveNow().then((saved) => {
                      if (!saved) return;
                      s.setupStep += 1;
                      draw();
                  })
                : finishSetup();
        case "setup-skip":
            return s.setupStep < 2
                ? ((s.setupStep += 1), draw())
                : finishSetup();
        case "test-notes":
            return api("test_notes").then((a) => {
                const out = $("#test-out");
                if (out && a) out.textContent = a.text;
            });
        case "show-older":
            return loadTasks(true).then(drawTasks);
        case "show-pass":
            s.fresh = new Set(s.passIds || []);
            s.pass = "";
            return redraw();
        case "blank": {
            const a = await api("new_page");
            return a && openPage(a.page);
        }
        case "back":
            return openStart();
        case "mark":
            return markNow();
        case "to-call":
            return followCall();
        case "using":
            return using(!$("#now"));
        case "end":
            return endCall();
        case "undo":
            return undo();
        case "copy":
            return (await api("copy", s.page.id)) && toast("Copied");
        case "improve":
            return improve();
        case "delete":
            return removePage(on("button"));
        case "add-note":
            return addNote();
        case "cut":
            return cut();
        case "send":
            return sendLine();
        case "stop": {
            const wasAsking = s.line.kind === "asking";
            s.line = READY;
            drawLine();
            return wasAsking && api("stop_ask");
        }
    }
    const owed = on(".owed [data-task]");
    if (owed && on("[role=checkbox]")) {
        await api("tick", owed.dataset.task, owed.dataset.n, true);
        await loadTasks();
        drawTasks();
        return;
    }
    const row = on("[data-open]");
    if (row) {
        const a = await api("open", row.dataset.open);
        return a && openPage(a.page);
    }
    if (s.view === "page") clickPage(e, on);
});

addEventListener("keydown", (e) => {
    const t = e.target;
    if (e.key === "Escape" && $("#now")) {
        using(false);
        return $("#using").focus();
    }
    if (e.code === "Space" && e.ctrlKey && canAsk()) {
        e.preventDefault();
        if (!e.repeat) listen();
        return;
    }
    if (t.isContentEditable) {
        if (e.key === "Escape") {
            t.textContent = t.dataset.was ?? t.textContent;
            t.blur();
        }
        if (e.key === "Enter" && !(e.shiftKey && t.dataset.edit === "text")) {
            e.preventDefault();
            t.blur();
        }
        return;
    }
    if (t.id === "say") return keyInLine(e);
    if (e.ctrlKey && e.key.toLowerCase() === "f") {
        e.preventDefault();
        return $("#find")?.focus();
    }
    if (e.ctrlKey && e.altKey && e.key.toLowerCase() === "m" && isLive()) {
        e.preventDefault();
        return markNow();
    }
    if (e.ctrlKey && e.key === "1") return fold(false);
    if (e.ctrlKey && e.key === "2" && s.page?.is_call) return fold(true);
    if (s.view === "start") {
        if (e.key === "Enter" && !t.closest("button,select,input")) startCall();
        return;
    }
    if (e.ctrlKey && e.key.toLowerCase() === "z" && !isLive()) {
        e.preventDefault();
        return undo();
    }
    if (t.id === "talk" && (e.key === " " || e.key === "Enter")) {
        e.preventDefault();
        if (!e.repeat) s.line.kind === "listening" ? heard() : listen();
        return;
    }
    if (e.key === "Escape" && s.adding != null) {
        s.adding = null;
        return drawLiveLine();
    }
    if (t.id === "add") {
        if (e.key === "Enter") {
            e.preventDefault();
            return addTyped(t.value);
        }
        if (e.key === "Escape") {
            s.adding = null;
            return drawLiveLine();
        }
        return;
    }
    if (
        s.view === "page" &&
        isLive() &&
        e.key.length === 1 &&
        !e.ctrlKey &&
        !e.metaKey &&
        !e.altKey
    ) {
        e.preventDefault();
        s.adding = e.key;
        drawLiveLine();
        const el = $("#add");
        if (el) {
            el.focus();
            el.setSelectionRange(1, 1);
        }
        return;
    }
    if (s.view === "page" && moveNotes(e)) return;
    if (e.key === "Tab" || t.closest("button,select,input")) return;
    if (e.key === "Escape") return pick(null);
    if (t.matches(".blk") && e.key === "Enter") return pick(t.dataset.b);
    if (canAsk() && e.key.length === 1 && !e.ctrlKey && !e.metaKey && !e.altKey)
        $("#say")?.focus();
});
addEventListener("keyup", (e) => {
    if ((e.code === "Space" || e.key === "Control") && s.line.end === "hold")
        heard();
});

/* ---------- begin ---------- */
async function begin() {
    const a = await api("call_state");
    if (a?.call) return showCall(a);
    const setup = await api("settings_page");
    if (setup?.needs_setup) {
        s.settings = setup;
        return openSetup();
    }
    await openStart();
}
/* Both the other scripts and Python must be there. Either can come last. */
let hasBegun = false;
function tryToBegin() {
    if (
        !hasBegun &&
        document.readyState === "complete" &&
        window.pywebview?.api
    ) {
        hasBegun = true;
        begin();
    }
}
addEventListener("load", tryToBegin);
addEventListener("pywebviewready", tryToBegin);
