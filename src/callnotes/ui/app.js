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
    busy: "", // the request that the model works on
    hearing: "", // how a spoken request ends: 'hold', 'click' or 'keys'. '' when not listening
    trouble: "", // what is wrong with the recording
    caption: null, // {speaker, text} of what is said now, for a few seconds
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
    if (s.view === "start") {
        h.innerHTML =
            '<b>call-notes</b><button class="push" id="blank">New page</button>';
        return;
    }
    const fold = p.is_call
        ? `<div class="fold push" role="group" aria-label="View">
    <button data-fold="" aria-pressed="${!s.talk}">Notes</button>
    <button data-fold="1" aria-pressed="${s.talk}">Conversation</button></div>`
        : '<span class="push"></span>';
    h.innerHTML =
        `<button id="back">${isLive() ? "<b>call-notes</b>" : "All notes"}</button>${fold}` +
        (p.can_undo && !isLive() && p.state === "page"
            ? '<button id="undo">Undo</button>'
            : "") +
        (isLive() || (p.state !== "page" && p.state !== "text")
            ? ""
            : '<button id="copy">Copy</button>');
}

function draw() {
    drawHeader();
    if (s.view === "start") drawStart();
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
            busy: "",
            fresh: new Set(),
        },
        more,
    );
    draw();
    main.scrollTo({ top: 0, behavior: "instant" });
}

async function openStart() {
    Object.assign(s, { view: "start", page: null, sel: null, node: null });
    await Promise.all([loadStart(), loadPages()]);
    if (s.view === "start") {
        draw();
        main.scrollTop = 0;
    }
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
                toast(`${$("#toast").textContent} ${event.problem}`.trim(), 9000);
            if (
                isOpen &&
                !s.busy &&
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
        case "blank": {
            const a = await api("new_page");
            return a && openPage(a.page);
        }
        case "back":
            return (s.call && !isLive()) || !s.call
                ? openStart()
                : toast("End the call first");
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
        if (!e.repeat) s.hearing ? heard() : listen();
        return;
    }
    if (e.key === "Tab" || t.closest("button,select,input")) return;
    if (e.key === "Escape") return pick(null);
    if (t.matches(".blk") && e.key === "Enter") return pick(t.dataset.b);
    if (canAsk() && e.key.length === 1 && !e.ctrlKey && !e.metaKey && !e.altKey)
        $("#say")?.focus();
});
addEventListener("keyup", (e) => {
    if ((e.code === "Space" || e.key === "Control") && s.hearing === "hold")
        heard();
});

/* ---------- begin ---------- */
async function begin() {
    const a = await api("call_state");
    if (a?.call) return showCall(a);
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
