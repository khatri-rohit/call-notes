"use strict";
/* A call, while it runs and afterwards: its notes, its conversation, and the line at the bottom. */
const task = (n) => n.content.kind === "task";
const name = (speaker) => (speaker === "Me" ? "Me" : s.page.them);
const cap = (text) => (text ? text[0].toUpperCase() + text.slice(1) : text);

function deadline(n) {
    const c = n.content,
        was =
            c.earlier_deadline && isLive()
                ? `<s>${esc(c.earlier_deadline)}</s> `
                : "";
    const edit = isLive()
        ? ""
        : ` contenteditable="plaintext-only" spellcheck="false" data-edit="deadline"`;
    return c.deadline
        ? ` <span class="when">${was}<span${edit}>${esc(c.deadline)}</span></span>`
        : "";
}

/* ---------- the words, with the important ones marked ---------- */
const isFrom = (quote, line) =>
    quote.at === line.start && quote.speaker === line.speaker;
function said(line, notes) {
    const t = line.text,
        spans = [];
    for (const n of notes)
        for (const q of n.quotes) {
            const at = isFrom(q, line) ? t.indexOf(q.text) : -1;
            if (at >= 0) spans.push([at, at + q.text.length]);
        }
    spans.sort((a, b) => a[0] - b[0]);
    let out = "",
        end = 0;
    for (let i = 0; i < spans.length; i++) {
        let [a, b] = spans[i];
        while (i + 1 < spans.length && spans[i + 1][0] <= b)
            b = Math.max(b, spans[++i][1]);
        out += `${esc(t.slice(end, a))}<mark>${esc(t.slice(a, b))}</mark>`;
        end = b;
    }
    return out + esc(t.slice(end));
}
function rowOf(line, i, notes = s.page.notes, withSide = true) {
    const beside = withSide
        ? notes.filter((n) => n.quotes[0] && isFrom(n.quotes[0], line))
        : [];
    const words = said(line, notes);
    return `<div class="row ${words.includes("<mark>") ? "has" : ""}" data-i="${i}"><span class="n">${esc(name(line.speaker))}</span><q>${words}</q>${withSide ? `<div class="side">${beside.map((n) => `<div data-n="${esc(n.id)}">${n.group === "Answered" ? `<s>${esc(n.content.text)}</s>` : esc(n.content.text)}<small>${esc(n.group)}${n.content.deadline ? `, ${esc(n.content.deadline)}` : ""}</small></div>`).join("")}</div>` : ""}</div>`;
}

/* ---------- the notes ---------- */
function item(n) {
    const isOpen = s.open === n.id,
        edit = isLive()
            ? ""
            : 'contenteditable="plaintext-only" spellcheck="false" data-edit="note"';
    const text = s.fresh.has(n.id)
        ? `<mark class="f">${esc(n.content.text)}</mark>`
        : esc(n.content.text);
    const source = s.page.lines.filter((l) =>
        n.quotes.some((q) => isFrom(q, l)),
    );
    return `<div class="it ${task(n) ? "" : "plain"} ${n.content.done ? "ok" : ""}" data-n="${esc(n.id)}">
    ${task(n) ? `<button role="checkbox" aria-checked="${n.content.done}" aria-label="Done: ${esc(n.content.text)}"></button>` : ""}<div><span class="tx" ${edit}>${text}</span>${deadline(n)}</div>
    ${source.length ? `<button class="why" aria-expanded="${isOpen}">${isOpen ? "Hide" : "Why?"}</button>` : "<span></span>"}
    ${isOpen ? `<div class="src">${source.map((l) => rowOf(l, -1, [n], false)).join("")}</div>` : ""}</div>`;
}
const lede = () => {
    const words = s.page.opening
        .map(([text, marked]) =>
            marked ? `<mark>${esc(text)}</mark>` : esc(text),
        )
        .join("");
    return words ? `<p class="lede">${words}</p>` : "";
};
function notesHtml() {
    const p = s.page,
        [mine, theirs, ...rest] = p.headings;
    const groups = (names) =>
        names
            .map((h) => {
                const notes = p.notes.filter((n) => n.group === h);
                return notes.length
                    ? `<section><h2>${esc(h)}</h2>${notes.map(item).join("")}</section>`
                    : "";
            })
            .join("");
    const add = '<button class="quiet" id="add-note">Add a note</button>';
    const unheard =
        p.unheard && !p.is_improving
            ? `<p style="margin-bottom:34px"><span class="hint problem">${esc(p.unheard)}</span></p>`
            : "";
    if (!p.notes.length)
        return isLive()
            ? '<p class="soft" style="font-size:21px">Listening. What matters will appear here.</p>'
            : `${unheard}<p class="soft">${p.is_improving ? "The notes are being written." : "There are no notes."}</p>${add}`;
    return `${unheard}${isLive() ? "" : lede()}<div class="cols"><div>${groups([mine, theirs])}</div><div>${groups(rest)}${add}</div></div>`;
}
function talkHtml() {
    const p = s.page,
        rows = p.lines.map((l, i) => [l.start, rowOf(l, i)]);
    const all = [
        ...rows,
        ...p.changes.map((c) => [c.at, `<p class="sw">${esc(c.text)}</p>`]),
    ].sort((a, b) => a[0] - b[0]);
    return (
        `<div>${all.map((r) => r[1]).join("")}</div>` +
        (all.length ? "" : '<p class="soft">Nothing was said yet.</p>')
    );
}
const callBody = () => (s.talk ? talkHtml() : notesHtml());
const body = () => {
    const b = $("#body");
    if (b) b.innerHTML = callBody();
};

/* ---------- movement that explains something ---------- */
function swipe(m) {
    if (m && !calm.matches)
        m.animate(
            [{ backgroundSize: "0% 92%" }, { backgroundSize: "100% 92%" }],
            {
                duration: Math.min(900, 260 + m.textContent.length * 9),
                easing: "ease-out",
                fill: "backwards",
            },
        );
}
/* Every note travels between its place in the conversation and its place in the notes. */
function fold(talk) {
    if (s.talk === talk) return;
    const from = {};
    $$("[data-n]").forEach((e) => {
        from[e.dataset.n] = e.getBoundingClientRect();
    });
    if (s.node) s.draft = "";
    Object.assign(s, { talk, open: null, sel: null, node: null });
    draw();
    main.scrollTop = isLive() ? 1e6 : 0;
    if (calm.matches) return;
    $$("[data-n]").forEach((e) => {
        const a = from[e.dataset.n],
            b = e.getBoundingClientRect();
        if (a)
            e.animate(
                [
                    {
                        transform: `translate(${a.left - b.left}px,${a.top - b.top}px)`,
                    },
                    { transform: "none" },
                ],
                { duration: 420, easing: "cubic-bezier(.3,.8,.3,1)" },
            );
    });
    $$(talk ? ".row .n,.row q" : "h2").forEach((e) =>
        e.animate([{ opacity: 0 }, { opacity: 1 }], { duration: 420 }),
    );
}

/* ---------- while the call runs ---------- */
/* These two only ask. Python answers with a "call" event, also when the small dialog or a
   failure started or ended the call, and followCall() then draws what is true. */
async function startCall() {
    const b = $("#start");
    if (b) {
        b.disabled = true;
        b.textContent = "Starting";
    }
    if (!(await api("start_call")) && b) {
        b.disabled = false;
        b.textContent = "Start";
    }
}
async function endCall() {
    $("#end").disabled = true;
    if (!(await api("end_call"))) {
        const e = $("#end");
        if (e) e.disabled = false;
    }
}
async function followCall(problem) {
    if (problem) toast(problem, 9000);
    const a = await api("call_state");
    if (!a) return;
    if (a.call) return showCall(a);
    const ended = s.call,
        wasOpen = isLive();
    if (!ended) return;
    s.call = null;
    if (!wasOpen) return s.view === "start" ? openStart() : undefined;
    const page = await api("open", ended.id);
    return page ? openPage(page.page) : openStart();
}
async function showCall(a) {
    const isNew = s.call?.id !== a.page.id;
    s.call = {
        id: a.page.id,
        app: a.call.app,
        begun: Date.now() - a.call.seconds * 1000,
    };
    if (isNew) Object.assign(s, { trouble: "", caption: null, stage: "" });
    if (!s.start) await loadStart();
    openPage(a.page);
}
const isAtEnd = () =>
    main.scrollHeight - main.scrollTop - main.clientHeight < 160;
const toEnd = () =>
    main.scrollTo({ top: 1e6, behavior: calm.matches ? "instant" : "smooth" });

/* The caption shows what is said now, and goes away by itself. */
const CAPTION_SECONDS = 6;
let captionTimer;
function hear({ speaker, text }) {
    s.caption = { speaker, text };
    s.stage = "";
    clearTimeout(captionTimer);
    captionTimer = setTimeout(() => {
        s.caption = null;
        drawCaption();
    }, CAPTION_SECONDS * 1000);
    drawCaption();
}
function hearLine(line) {
    hear(line);
    if (!isLive()) return;
    /* New notes bring all lines along, so this one can be there already. */
    const isKnown = s.page.lines.some(
        (l) =>
            l.start === line.start &&
            l.speaker === line.speaker &&
            l.text === line.text,
    );
    if (isKnown) return;
    s.page.lines.push(line);
    s.page.lines.sort((a, b) => a.start - b.start);
    if (s.talk) {
        const end = isAtEnd();
        body();
        if (end) toEnd();
    }
}
function hearNotes(event) {
    const end = isAtEnd(),
        y = main.scrollTop;
    s.page = event.page;
    s.fresh = new Set(event.new);
    body();
    if (s.talk) {
        $$(".row").forEach((r) => {
            if ($$("[data-n]", r).some((n) => s.fresh.has(n.dataset.n)))
                $$("mark", r).forEach(swipe);
        });
        if (end) toEnd();
        else main.scrollTop = y;
        return;
    }
    main.scrollTop = y;
    $$("mark.f").forEach(swipe);
    const mine = s.fresh;
    setTimeout(() => {
        // a timer, not an animation, because a hidden window has none
        if (s.fresh !== mine) return;
        s.fresh = new Set();
        $$("mark.f").forEach((m) => m.replaceWith(m.textContent));
    }, 3600);
}
let troubleTimer;
function showTrouble(event) {
    s.trouble = event.text;
    clearTimeout(troubleTimer);
    if (event.text && !event.is_lasting)
        troubleTimer = setTimeout(() => {
            s.trouble = "";
            drawCaption();
        }, 9000);
    drawCaption();
}
function hearSwitch(text) {
    if (isLive()) {
        s.page.changes.push({ at: elapsed(), text });
        if (s.talk) body();
    }
    showTrouble({
        text: text.startsWith("Unplugged") ? text : "",
        is_lasting: false,
    });
    loadStart();
}

/* One place decides what the line says: the words of this moment, else a problem, else that
   it listens. So drawing it again, after switching the view, never changes it. */
function captionNow() {
    if (s.trouble) return { text: s.trouble, isProblem: true };
    if (s.status) return { text: s.status, isProblem: true };
    if (s.caption)
        return {
            text: `${cap(name(s.caption.speaker))}: ${s.caption.text}`,
            isProblem: false,
        };
    return { text: s.stage || "Listening", isProblem: false };
}
function drawCaption() {
    const c = $(".cap");
    if (!c) return;
    const { text, isProblem } = captionNow(),
        e = document.createElement("span");
    e.className = isProblem ? "bad" : "";
    e.textContent = text;
    c.replaceChildren(e);
    c.classList.toggle("fit", isProblem || e.offsetWidth < c.clientWidth); // else the end shows
}
function drawLiveLine() {
    const add =
        s.adding != null
            ? `<input id="add" autocomplete="off" aria-label="Your note" value="${esc(s.adding)}">`
            : "";
    bar.innerHTML = `<div class="wrap"><button id="using" aria-expanded="false" aria-label="Recording ${esc(s.call.app)}. Change"><span class="rec">${mmss(elapsed())}</span><u>${esc(s.call.app)}</u></button><div class="cap fit" aria-live="off"></div>${add}<button id="mark">Mark</button><button id="end">End call</button></div>`;
    drawCaption();
}
setInterval(() => {
    const r = $(".rec");
    if (r && isLive()) r.textContent = mmss(elapsed());
}, 500);

/* Change what is recorded without leaving the call. */
function using(open) {
    $("#now")?.remove();
    $("#using")?.setAttribute("aria-expanded", open);
    if (!open || !isLive() || !s.start) return;
    bar.insertAdjacentHTML(
        "afterbegin",
        `<div id="now"><div class="wrap">${sentence("Recording")}<p class="soft">${esc(s.trouble || "Changes apply at once, and the call keeps recording.")}</p></div></div>`,
    );
}
