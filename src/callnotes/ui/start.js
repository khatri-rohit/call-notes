"use strict";
/* The start page: one sentence, what to know about it, and earlier notes. */
async function loadStart() {
    const a = await api("start_page");
    if (a) s.start = a;
}
async function loadPages() {
    const a = await api("pages", s.search);
    if (a) s.pages = a.pages;
}
async function loadTasks(older = false) {
    const a = await api("open_tasks", older);
    if (a) s.tasks = a;
}

const BROWSERS = /^(arc|brave|chrome|firefox|msedge|opera|vivaldi)$/i;
const option = (value, text, chosen) =>
    `<option value="${esc(value)}" ${chosen ? "selected" : ""}>${esc(text)}</option>`;
const appName = (name) =>
    name
        ? BROWSERS.test(name)
            ? `${name} (every open tab)`
            : name
        : "any app (all sound)";

function pickApp() {
    const c = s.start;
    return `<select id="app" aria-label="App to record">${c.apps.map((a) => option(a, appName(a), a === c.app)).join("")}${option("", appName(""), !c.app)}</select>`;
}
function pickDevice(part, label) {
    const c = s.start,
        follows = c[`follows_${part}`],
        standard = c[`default_${part}`];
    return `<select id="${part}" aria-label="${label}">${standard ? option("", `${standard}, same as Windows`, follows) : ""}${c[`${part}s`].map((d) => option(d, d, !follows && d === c[part])).join("")}</select>`;
}
const sentence = (start) =>
    `<p class="ask">${start} ${pickApp()}${s.start.app ? "" : ` through my ${pickDevice("speaker", "Speaker")}`} with my ${pickDevice("microphone", "Microphone")}</p>`;

function drawStart() {
    const c = s.start;
    if (!c) {
        root.innerHTML =
            '<p class="soft">Windows did not say what can be recorded. Start the app again.</p>';
        return;
    }
    root.innerHTML = s.call
        ? `<p class="ask">A call is being recorded.</p><div class="go"><button class="btn" id="to-call">Back to the call</button></div>`
        : `${sentence("Take notes on my call in")}
      <div class="go"><button class="btn" id="start">Start</button><span class="soft"><span class="hint"></span> Tell everyone that you are recording.${c.is_cloud ? " The words, never the sound, go to your notes model while you talk." : ""}</span></div>`;
    root.insertAdjacentHTML(
        "beforeend",
        '<div id="owed"></div><input class="find" id="find" type="search" placeholder="Find in earlier notes" aria-label="Find in earlier notes" autocomplete="off"><ul class="hits"></ul><ul class="past"></ul>',
    );
    $("#find").value = s.search;
    drawHint();
    drawTasks();
    drawHits();
    drawPast();
}

function taskItem(t) {
    return `<li class="it" data-task="${esc(t.page)}" data-n="${esc(t.note)}"><button role="checkbox" aria-checked="false" aria-label="Done: ${esc(t.text)}"></button><div><span class="tx">${esc(t.text)}</span>${t.deadline ? ` <span class="when">${esc(t.deadline)}</span>` : ""} <span class="soft">${esc(t.heading)}, ${esc(t.day)}</span></div></li>`;
}
function drawTasks() {
    const box = $("#owed");
    if (!box) return;
    const tasks = s.tasks || { mine: [], theirs: [], older: 0 };
    if (!tasks.mine.length && !tasks.theirs.length && !tasks.older) {
        box.innerHTML = "";
        return;
    }
    const older = tasks.older
        ? `<button class="quiet" id="show-older">Show older</button>`
        : "";
    box.innerHTML =
        (tasks.mine.length
            ? `<h2>For you</h2><ul class="owed">${tasks.mine.map(taskItem).join("")}</ul>`
            : "") +
        (tasks.theirs.length
            ? `<h2>Waiting for others ${tasks.theirs.length}</h2><ul class="owed">${tasks.theirs.map(taskItem).join("")}</ul>`
            : "") +
        older;
}

function drawHits() {
    const list = $(".hits");
    if (!list) return;
    const hits = s.hits || [];
    if (!s.search || !hits.length) {
        list.innerHTML = "";
        return;
    }
    list.innerHTML = hits
        .map(
            (h) =>
                `<li><button data-open="${esc(h.page)}"><span class="soft">${esc(h.day)}</span><span>${highlight(h.text)}</span></button></li>`,
        )
        .join("");
}

function drawHint() {
    const h = $(".hint");
    if (!h || !s.start) return;
    h.textContent = s.start.ready || s.start.hint;
    h.classList.toggle(
        "problem",
        s.start.is_ready_problem || s.start.is_problem,
    );
}

function drawPast() {
    const list = $(".past");
    if (!list) return;
    list.innerHTML =
        s.pages
            .map(
                (p) =>
                    `<li><button data-open="${esc(p.id)}"><span class="soft">${esc(p.day)}</span><b><span>${esc(p.heading)}</span></b><span class="soft">${esc(p.about)}</span></button></li>`,
            )
            .join("") ||
        `<li class="none">${s.search ? "Nothing found." : "Your notes will appear here."}</li>`;
}

let findTimer;
addEventListener("input", (e) => {
    if (e.target.id !== "find") return;
    s.search = e.target.value;
    clearTimeout(findTimer);
    findTimer = setTimeout(async () => {
        const asked = s.search;
        const found = await api("search", asked);
        if (asked !== s.search) return;
        if (found) {
            s.pages = found.pages;
            s.hits = found.hits;
        }
        drawHits();
        drawPast();
    }, 200);
});

addEventListener("change", async (e) => {
    const part = e.target.id;
    if (!["app", "speaker", "microphone"].includes(part)) return;
    const a = await api("choose", part, e.target.value);
    if (a) s.start = a;
    else await loadStart();
    if (s.call && isLive()) {
        s.call.app = s.start.app || "all sound";
        drawLine();
        using(true);
    } else if (s.view === "start") redraw();
    $(`#${part}`)?.focus();
});

/* Apps open and headsets are plugged in while this page waits. */
setInterval(async () => {
    if (s.view !== "start" || s.call || document.hidden || $("select:focus"))
        return;
    const before = JSON.stringify(s.start);
    await loadStart();
    if (
        s.view !== "start" ||
        s.call ||
        JSON.stringify(s.start) === before ||
        $("select:focus")
    )
        return;
    const old = $(".ask");
    if (old) {
        old.outerHTML = sentence("Take notes on my call in");
        drawHint();
    }
}, 4000);
