"use strict";
/* First start and Settings. Python stores the values; this only draws and sends them. */

async function loadSettings() {
    const a = await api("settings_page");
    if (a) s.settings = a;
}

function locked(name) {
    return s.settings?.locked?.includes(name);
}

function field(name, label, value, extra = "") {
    const freeze = locked(name);
    return `<label>${esc(label)}${freeze ? ' <span class="soft">Set by an environment variable</span>' : ""}
    <input id="${esc(name)}" value="${esc(value)}" ${freeze ? "disabled" : ""} ${extra}></label>`;
}

function dropdown(name, label, value, options) {
    const freeze = locked(name);
    return `<label>${esc(label)}${freeze ? ' <span class="soft">Set by an environment variable</span>' : ""}
    <select id="${esc(name)}" ${freeze ? "disabled" : ""}>${options
        .map(([v, t]) => option(v, t, v === value))
        .join("")}</select></label>`;
}

const SETTINGS = [
    "YOUR_NAME",
    "SUMMARY_LANGUAGE",
    "VOCABULARY",
    "SUMMARY_PROVIDER",
    "SUMMARY_URL",
    "SUMMARY_MODEL",
    "LANGUAGE",
    "SPEECH_DEVICE",
    "KEEP_AUDIO",
    "DATA_DIR",
];

/* What to save: the one field that changed, or all that this step of the first start shows.
   Saving more would fix values that the user never chose. */
function settingsValues(only) {
    const shown = only ? [only] : SETTINGS.map((id) => $(`#${id}`));
    return Object.fromEntries(
        shown
            .filter((el) => el && !el.disabled && SETTINGS.includes(el.id))
            .map((el) => [el.id, el.value]),
    );
}

/* Blank means "leave the saved key alone", because the field never shows it. */
function keyValue() {
    return $("#SUMMARY_API_KEY")?.value || null;
}

async function saveNow(only) {
    const a = await api("save_settings", settingsValues(only), keyValue());
    if (!a) return null;
    s.settings = a.settings;
    if (a.applied === "next") toast("Saved. This call keeps the old settings.");
    return a;
}

function leavesPc(c) {
    if (
        c.SUMMARY_PROVIDER === "none" ||
        $("#SUMMARY_PROVIDER")?.value === "none"
    )
        return "Nothing leaves this PC.";
    const provider = $("#SUMMARY_PROVIDER")?.value || c.summary_provider;
    const model = $("#SUMMARY_MODEL")?.value || c.summary_model;
    const url = $("#SUMMARY_URL")?.value || c.summary_url;
    const cloud =
        (provider === "ollama" && String(model).endsWith("cloud")) ||
        !/localhost|127\.0\.0\.1/.test(url);
    return cloud
        ? "The words, never the sound, go to your notes provider."
        : "Nothing leaves this PC.";
}

function drawSetup() {
    const c = s.settings,
        step = s.setupStep || 0;
    const steps = [
        {
            title: "Your name",
            body: `${field("YOUR_NAME", "As people say it on calls", c.your_name)}
        <p class="soft">So “Sam will do it” becomes your task. You can skip this.</p>`,
        },
        {
            title: "Who writes the notes",
            body: `${dropdown("SUMMARY_PROVIDER", "Notes", c.summary_provider, [
                ["ollama", "Ollama on this PC"],
                ["openai", "A provider with an API key"],
                ["none", "Nobody for now"],
            ])}
        ${field("SUMMARY_URL", "Address", c.summary_url)}
        ${field("SUMMARY_MODEL", "Model", c.summary_model)}
        ${field("SUMMARY_API_KEY", "API key", "", 'type="password" autocomplete="off" placeholder="' + (c.has_api_key ? "Already saved" : "") + '"')}
        <p class="soft" id="leaves">${esc(leavesPc(c))}</p>
        <p><button id="test-notes" class="quiet">Test</button> <span class="soft" id="test-out"></span></p>`,
        },
        {
            title: "Speech",
            body: `<p class="soft">${c.speech_ready ? "Docker is running and speech to text answers." : "Start Docker Desktop, then come back. You can skip this and start a call later."}</p>
        ${dropdown("SPEECH_DEVICE", "Use", c.speech_device, [
            ["cuda", "Graphics card (faster)"],
            ["cpu", "Processor (works anywhere)"],
        ])}
        ${field("LANGUAGE", "Spoken language, such as en or hi. Blank = detect", c.language)}`,
        },
    ];
    const now = steps[step];
    root.innerHTML = `<h1>${esc(now.title)}</h1><form id="setup" class="form">${now.body}
    <div class="go"><button class="btn" id="setup-next" type="button">${step < 2 ? "Next" : "Done"}</button>
    <button class="quiet" id="setup-skip" type="button">Skip</button></div></form>`;
}

function drawSettings() {
    const c = s.settings;
    if (!c) {
        root.innerHTML = "<p class='soft'>Settings could not be loaded.</p>";
        return;
    }
    root.innerHTML = `<h1>Settings</h1>
    <form class="form" id="prefs">
    <h2>You</h2>
    ${field("YOUR_NAME", "Your name", c.your_name)}
    ${field("SUMMARY_LANGUAGE", "Language of the notes", c.summary_language)}
    ${field("VOCABULARY", "Words that are often misheard, separated by commas", c.vocabulary)}
    <h2>Notes</h2>
    ${dropdown("SUMMARY_PROVIDER", "Who writes them", c.summary_provider, [
        ["ollama", "Ollama on this PC"],
        ["openai", "A provider with an API key"],
        ["none", "Nobody for now"],
    ])}
    ${field("SUMMARY_URL", "Address", c.summary_url)}
    ${field("SUMMARY_MODEL", "Model", c.summary_model)}
    ${field("SUMMARY_API_KEY", "API key", "", 'type="password" autocomplete="off" placeholder="' + (c.has_api_key ? "Already saved" : "") + '"')}
    <p class="soft" id="leaves">${esc(leavesPc(c))}</p>
    <p><button id="test-notes" class="quiet" type="button">Test</button> <span class="soft" id="test-out"></span></p>
    <h2>Speech</h2>
    ${field("LANGUAGE", "Spoken language, such as en or hi. Blank = detect", c.language)}
    ${dropdown("SPEECH_DEVICE", "Use", c.speech_device, [
        ["cuda", "Graphics card (faster)"],
        ["cpu", "Processor (works anywhere)"],
    ])}
    <p class="soft">${c.speech_ready ? "Docker is running." : "Start Docker Desktop for speech to text."}</p>
    <h2>Recordings</h2>
    ${dropdown("KEEP_AUDIO", "Keep the audio", c.keep_audio, [
        ["yes", "Yes, so notes can be redone"],
        ["no", "No, delete it after notes"],
    ])}
    ${field("DATA_DIR", "Where files are", c.data_dir)}
    <p class="soft">Another folder is used from the next call. Files that exist are not moved.</p>
    ${c.in_call ? '<p class="soft">A change applies to the next call.</p>' : ""}
    </form>`;
}

async function openSettings() {
    await loadSettings();
    s.view = "settings";
    s.page = null;
    draw();
}

async function openSetup() {
    await loadSettings();
    s.view = "setup";
    s.setupStep = 0;
    s.page = null;
    draw();
}

async function finishSetup() {
    if (!(await saveNow())) return;
    s.view = "start";
    await openStart();
}

addEventListener("change", (e) => {
    if (
        e.target.id === "SUMMARY_PROVIDER" ||
        e.target.id === "SUMMARY_URL" ||
        e.target.id === "SUMMARY_MODEL"
    ) {
        const el = $("#leaves");
        if (el && s.settings) el.textContent = leavesPc(s.settings);
    }
    if (e.target.closest("#prefs")) saveNow(e.target);
});
/* Enter in a form would load the page again. In the first start it means Next. */
addEventListener("submit", (e) => {
    e.preventDefault();
    $("#setup-next")?.click();
});
