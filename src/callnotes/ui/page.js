"use strict";
/* The open page: its head, its blocks, and the line that takes requests. */
const blockOf = (id) => s.page?.blocks?.find((b) => b.id === id);
const chosen = () => blockOf(s.sel);
const shellOf = (id) => $(`[data-b="${CSS.escape(id)}"]`);
const canAsk = () =>
    s.view === "page" && s.page.state === "page" && !isLive() && s.line.kind === "ready";
/* Whether an answer is on its way, so that the page must not change under it. */
const isWaiting = () => ["transcribing", "asking"].includes(s.line.kind);
const amount = (v) =>
    Number(v).toLocaleString("en", { maximumFractionDigits: 2 });

/* ---------- drawing ---------- */
function drawPage() {
    const p = s.page;
    if (p.state !== "page") {
        const about = {
            unfinished: p.has_audio
                ? "This recording has no notes yet."
                : "Nothing was recorded. There is no sound in this call.",
            damaged: "This page cannot be read. Its files are still there.",
            text: "",
        }[p.state];
        root.innerHTML = `<h1>${esc(p.heading)}</h1><p class="meta state">${p.is_improving ? esc(p.progress || "Waiting") : ""}</p>${p.text ? `<div class="old">${esc(p.text)}</div>` : `<p>${about}</p>`}${foot()}`;
        return;
    }
    const edit = isLive()
        ? ""
        : 'contenteditable="plaintext-only" spellcheck="false" role="textbox"';
    const title = p.title || (p.is_call ? p.heading : "Untitled");
    const meta = p.is_call
        ? `${isLive() ? "" : `${p.title ? esc(p.when) : ""}${p.length ? `${p.title ? ", " : ""}${esc(p.length)}, ` : p.title ? ", " : ""}`}with <span data-edit="them" ${edit} aria-label="Name of the other person">${esc(p.them)}</span>${p.app ? ` on ${esc(p.app)}` : ""}`
        : esc(p.when);
    const changed =
        !isLive() && s.pass
            ? `<p class="soft pass">${esc(s.pass)} <button class="quiet" id="show-pass">Show</button></p>`
            : "";
    root.innerHTML = `<h1 data-edit="title" ${edit} aria-label="Title">${esc(isLive() ? "Your call" : title)}</h1><p class="meta">${meta}</p>${changed}${p.is_call ? `<div id="body">${callBody()}</div>` : ""}<div id="blocks">${s.talk ? "" : p.blocks.map(shell).join("")}</div>${isLive() || s.talk ? "" : foot()}`;
    if (!s.talk) p.blocks.forEach(paint);
}
function foot() {
    const p = s.page,
        label =
            p.state === "page"
                ? "Improve again"
                : p.state === "text"
                  ? "Make new notes from the recording"
                  : "Make the notes";
    const canImprove =
        p.has_audio &&
        !p.is_improving &&
        (p.is_call || p.state !== "page") &&
        p.state !== "damaged";
    return `<div class="foot">${canImprove ? `<button id="improve">${label}</button>` : ""}<button id="delete">Delete</button></div>`;
}

function inner(b) {
    const old = s.changed?.id === b.id ? s.changed.old : null,
        title = b.title ? `<h3>${esc(b.title)}</h3>` : "";
    if (b.kind === "text")
        return `${title}<p class="${old ? "new" : ""}" contenteditable="plaintext-only" spellcheck="false" data-edit="text">${esc(b.text)}</p>${b.is_message ? '<button class="quiet" data-copy>Copy message</button>' : ""}`;
    if (b.kind === "table") {
        const mark = (row, x, y) =>
            old &&
            old.kind === "table" &&
            (x >= old.columns.length ||
                (y < 0 ? old.columns : (old.rows[y] ?? []))[x] !== row[x])
                ? "new"
                : "";
        return `${title}<div class="wide"><table><thead><tr style="--i:0">${b.columns.map((c, x) => `<th class="${mark(b.columns, x, -1)}">${esc(c)}</th>`).join("")}</tr></thead><tbody>${b.rows.map((r, y) => `<tr style="--i:${y + 1}">${r.map((c, x) => `<td class="${mark(r, x, y)}">${esc(c)}</td>`).join("")}</tr>`).join("")}</tbody></table></div>`;
    }
    if (b.kind === "chart") {
        const unit =
            b.unit && b.unit.toLowerCase() !== b.title.toLowerCase()
                ? `<p class="soft" style="font-size:16px">${esc(b.unit)}</p>`
                : "";
        if (b.is_line) return `${title}${unit}<div class="wide"></div>`;
        const top = Math.max(...b.points.map((p) => Math.abs(p.value))) || 1;
        return `${title}${unit}${b.points.map((p, i) => `<div class="bar ${p.is_marked ? "new" : ""}" style="--i:${i}"><span>${esc(p.label)}</span><div><i style="width:${(Math.abs(p.value) / top) * 80}%"></i><b>${esc(amount(p.value))}</b></div></div>`).join("")}`;
    }
    return `${title}<div class="wide"></div>`;
}
const shell = (b) =>
    `<div class="blk ${s.sel === b.id ? "sel" : ""}" data-b="${esc(b.id)}" tabindex="0" aria-label="${esc(b.title || "Text")}">${inner(b)}</div>`;
function paint(b) {
    const el = shellOf(b.id) && $(".wide", shellOf(b.id));
    if (!el) return;
    if (b.kind === "diagram") {
        const old =
            s.changed?.id === b.id && s.changed.old?.kind === "diagram"
                ? s.changed.old
                : null;
        const isNew = (n) =>
            old && !old.nodes.some((o) => o.id === n.id && o.label === n.label);
        drawDiagram(
            b,
            el,
            new Set(b.nodes.filter(isNew).map((n) => n.id)),
            s.sel === b.id ? s.node : null,
        );
    } else if (b.kind === "chart" && b.is_line) drawCurve(b, el);
}

/* ---------- the line at the bottom ---------- */
function drawLine() {
    bar.hidden = s.view !== "page" || !s.page || s.page.state !== "page";
    if (bar.hidden) {
        bar.innerHTML = "";
        return;
    }
    if (isLive()) return drawLiveLine();
    if (s.line.kind === "listening") {
        bar.innerHTML =
            '<div class="wrap"><button id="talk" class="rec">Listening</button><div class="hear" aria-live="polite"></div></div>';
        $(".hear").textContent = s.draft
            ? `${s.draft} …`
            : HOW_TO_END[s.line.end];
        return;
    }
    if (isWaiting()) {
        const [doing, text] =
            s.line.kind === "asking"
                ? ["Working on it", s.line.text]
                : ["Writing what you said", s.draft];
        bar.innerHTML = `<div class="wrap"><span class="state">${doing}</span><span class="busy">${esc(text)}</span><button id="stop">Stop</button></div>`;
        return;
    }
    const b = chosen();
    const hint = b
        ? `Change ${b.title ? b.title.toLowerCase() : "this text"}`
        : s.page.is_call
          ? "Ask for a message, a diagram, anything"
          : "Write, or ask for a table or a diagram";
    bar.innerHTML = `<div class="wrap"><button id="talk" title="Hold it, or click to start and to finish. Then Enter to send. Or hold Ctrl + Space">Speak</button><input id="say" autocomplete="off" value="${esc(s.draft)}" aria-label="Ask for something, or write" placeholder="${esc(hint)}"><button id="send">Enter</button><span class="state"></span>${b ? '<button id="cut">Remove</button>' : ""}</div>`;
    drawState();
}
addEventListener("input", (e) => {
    if (e.target.id === "say") s.draft = e.target.value;
});
function drawState() {
    const e = $(".meta.state") ?? $("#line .state");
    if (e && !isWaiting())
        e.textContent = s.page?.is_improving
            ? s.page.progress || "Improving from the full recording"
            : "";
}
addEventListener("focusin", (e) => {
    if (e.target.isContentEditable) e.target.dataset.was = e.target.textContent;
});

function keyInLine(e) {
    if (e.key === "Enter") {
        e.preventDefault();
        ask(e.target.value);
    }
    if (e.key === "Escape") {
        e.target.blur();
        pick(null);
    }
}
function sendLine() {
    const say = $("#say");
    if (say) ask(say.value);
}

/* ---------- requests ---------- */
const hold = () => {
    const asked = s.page.id;
    return () => s.page?.id === asked;
};
async function ask(text) {
    text = text.trim();
    if (!text || !canAsk()) return;
    if (s.node) return change("rename_node", s.sel, s.node, text);
    const asking = { kind: "asking", text, target: s.sel, old: chosen() };
    s.draft = text; // kept until the answer is there
    s.line = asking;
    drawLine();
    const started = await api("ask", s.page.id, text, asking.target);
    if (!started && s.line === asking) {
        s.line = READY;
        drawLine();
    }
}

function hearAsked(event) {
    if (s.line.kind !== "asking") return;
    const { target, old } = s.line;
    s.line = READY;
    if (event.error) {
        toast(event.error, 7000);
        return drawLine();
    }
    if (!event.page) return drawLine();
    s.draft = "";
    s.changed = event.changed
        ? { id: event.changed, old: target ? old : null }
        : null;
    const y = main.scrollTop;
    s.page = event.page;
    s.talk = false;
    if (!target) s.sel = null;
    draw();
    main.scrollTop = y;
    if (target) return;
    const e = shellOf(event.changed);
    e?.classList.add("in");
    setTimeout(() => e?.classList.remove("in"), 1700);
    e?.scrollIntoView({
        block: "center",
        behavior: calm.matches ? "instant" : "smooth",
    });
}

const HOW_TO_END = {
    hold: "Let go when you are done",
    click: "Press again when you are done",
};
async function listen() {
    if (!canAsk()) return;
    const started = api("listen");
    s.line = { kind: "listening", end: "hold", started };
    drawLine();
    if (!(await started) && s.line.started === started) {
        s.line = READY;
        drawLine();
    }
}
/* Letting go early waits until the microphone is open. */
async function heard() {
    const { started } = s.line;
    if (!(await started) || s.line.started !== started) return;
    const transcribing = { kind: "transcribing" };
    s.line = transcribing;
    drawLine();
    // The name of a box is replaced, unless you changed it already.
    const label = s.node && nodeOf(s.sel, s.node)?.label;
    const a = await api("heard", s.draft === label ? "" : s.draft);
    if (s.line !== transcribing) return; // stopped, or another page is open
    s.line = READY;
    if (a?.text) s.draft = a.text;
    drawLine();
    if (!a) return;
    if (!a.text) return toast("Nothing was heard. Try again, or type.");
    const say = $("#say");
    say.focus();
    say.setSelectionRange(say.value.length, say.value.length);
    say.scrollLeft = say.scrollWidth;
}
let pressedAt = 0;
addEventListener("pointerdown", (e) => {
    if (e.target.closest("#talk")) {
        if (s.line.kind === "listening") return heard();
        pressedAt = Date.now();
        return listen();
    }
    grab(e);
});
/* A long press ends when it is let go. A short one listens until the next. */
addEventListener("pointerup", () => {
    if (s.line.kind === "listening" && pressedAt) {
        if (Date.now() - pressedAt > 400) heard();
        else {
            s.line = { ...s.line, end: "click" };
            drawLine();
        }
    }
    pressedAt = 0;
    drop();
});

/* ---------- changes without the model ---------- */
async function change(method, ...args) {
    const isStill = hold(),
        a = await api(method, s.page.id, ...args);
    if (!isStill()) return null;
    if (a) {
        s.page = a.page;
        if (s.node) s.draft = "";
        s.node = null;
        s.changed = null;
        if (!chosen()) s.sel = null;
    }
    redraw();
    return a;
}
const undo = () => change("undo");
const nodeOf = (id, node) =>
    s.page.blocks
        .find((b) => b.id === id)
        ?.nodes?.find((n) => n.id === node);
function pick(id, node = null) {
    if (s.sel === id && s.node === node) return;
    // A chosen box has its name in the line. A request stays when you point at a block.
    if (node) s.draft = nodeOf(id, node)?.label ?? "";
    else if (s.node) s.draft = "";
    Object.assign(s, { sel: id, node });
    $$(".blk").forEach((e) => e.classList.toggle("sel", e.dataset.b === id));
    $$(".node").forEach((g) =>
        g.classList.toggle(
            "on",
            !!node &&
                g.dataset.node === node &&
                g.closest(".blk").dataset.b === id,
        ),
    );
    if (canAsk()) drawLine();
    if (node) $("#say")?.select();
}
const cut = () =>
    s.node
        ? change("remove_node", s.sel, s.node)
        : change("remove_block", s.sel);
async function improve() {
    const a = await api("improve", s.page.id);
    if (a) {
        s.page = a.page;
        redraw();
    }
}
async function removePage(button) {
    if (!button.dataset.sure) {
        button.dataset.sure = 1;
        button.textContent = "Move to the recycle bin?";
        setTimeout(() => {
            if (button.isConnected) {
                delete button.dataset.sure;
                button.textContent = "Delete";
            }
        }, 4000);
        return;
    }
    if (await api("delete", s.page.id)) {
        toast("Moved to the Windows recycle bin");
        openStart();
    }
}
function addNote() {
    $("#add-note").outerHTML =
        '<div class="it plain"><div><span class="tx" contenteditable="plaintext-only" data-edit="new-note" aria-label="New note" style="display:block;min-height:1.4em"></span></div></div>';
    $("[data-edit=new-note]").focus();
}
addEventListener("focusout", async (e) => {
    const t = e.target,
        kind = t.dataset?.edit;
    if (!kind || (!t.isConnected && kind !== "text")) return;
    const text = (kind === "text" ? t.innerText : t.textContent).trim(),
        was = (t.dataset.was ?? "").trim();
    if (text === was) {
        if (kind === "new-note") redraw();
        return waitingPage();
    }
    const note = t.closest("[data-n]")?.dataset.n;
    /* Wait for the click that ended the editing, since drawing again would swallow it. */
    await new Promise((done) => setTimeout(done, 160));
    switch (kind) {
        case "title":
            return change("rename", text);
        case "them":
            return change("rename_other", text);
        case "note":
            return change("rewrite", note, text);
        case "deadline":
            return change("set_deadline", note, text);
        case "new-note":
            return change("add_note", text);
        case "text": {
            const b = t.closest(".blk").dataset.b;
            return text
                ? change("write_text", b, text)
                : change("remove_block", b);
        }
    }
});
/* The full pass can end while the user types. Its page is shown afterwards. */
function waitingPage() {
    if (s.waiting && s.waiting.id === s.page?.id && !isWaiting()) {
        s.page = s.waiting;
        redraw();
    }
    s.waiting = null;
}

function clickPage(e, on) {
    const p = s.page;
    let m;
    if ((m = on("[data-fold]"))) return fold(!!m.dataset.fold);
    if (on("[data-copy]"))
        return api("copy_text", blockOf(on(".blk").dataset.b).text).then(
            (a) => a && toast("Copied"),
        );
    if ((m = on(".it>[role=checkbox]"))) {
        const n = p.notes.find((n) => n.id === m.parentNode.dataset.n),
            isDone = !n.content.done;
        m.setAttribute("aria-checked", isDone);
        m.parentNode.classList.toggle("ok", isDone);
        return change("tick", n.id, isDone);
    }
    if ((m = on(".why"))) {
        const id = m.closest(".it").dataset.n;
        s.open = s.open === id ? null : id;
        s.fresh = new Set();
        body();
        if (s.open) $$(".src mark").forEach(swipe);
        return $(`[data-n="${CSS.escape(id)}"] .why`)?.focus();
    }
    if (on(".side [data-n]")) return fold(false);
    if (!isLive() && p.state === "page" && on("main") && !on(".node")) {
        const b = on(".blk");
        pick(b ? b.dataset.b : null);
    }
}

/* ---------- dragging a box ---------- */
let drag = null;
function grab(e) {
    const g = e.target.closest(".node");
    if (!g || !canAsk()) return;
    const b = blockOf(g.closest(".blk").dataset.b),
        n = b.nodes.find((n) => n.id === g.dataset.node);
    drag = {
        b,
        n,
        x: e.clientX,
        y: e.clientY,
        from: [n.moved_x, n.moved_y],
        isMoving: false,
    };
}
addEventListener("pointermove", (e) => {
    if (!drag) return;
    const dx = e.clientX - drag.x,
        dy = e.clientY - drag.y;
    if (!drag.isMoving && Math.hypot(dx, dy) < 5) return;
    drag.isMoving = true;
    shellOf(drag.b.id).classList.remove("in");
    [drag.n.moved_x, drag.n.moved_y] = [drag.from[0] + dx, drag.from[1] + dy];
    paint(drag.b);
});
function drop() {
    const d = drag;
    drag = null;
    if (!d) return;
    if (d.isMoving)
        change("move_node", d.b.id, d.n.id, d.n.moved_x, d.n.moved_y);
    else pick(d.b.id, d.n.id);
}
addEventListener("pointercancel", () => {
    if (drag) {
        [drag.n.moved_x, drag.n.moved_y] = drag.from;
        paint(drag.b);
    }
    drag = null;
    pressedAt = 0;
});

let width = innerWidth;
addEventListener("resize", () => {
    if (innerWidth !== width && s.view === "page" && s.page.blocks && !s.talk) {
        width = innerWidth;
        s.page.blocks.forEach(paint);
    }
});
