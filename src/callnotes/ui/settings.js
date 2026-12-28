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
    return `<label>${esc(label)}${freeze ? ' <span class="soft">Set in .env</span>' : ""}
    <input id="${esc(name)}" value="${esc(value)}" ${freeze ? "disabled" : ""} ${extra}></label>`;
}

function pick(name, label, value, options) {
    const freeze = locked(name);
    return `<label>${esc(label)}${freeze ? ' <span class="soft">Set in .env</span>' : ""}
    <select id="${esc(name)}" ${freeze ? "disabled" : ""}>${options
        .map(([v, t]) => option(v, t, v === value))
        .join("")}</select></label>`;
}

function settingsValues() {
    const g = (id) => $(`#${id}`)?.value ?? "";
    return {
        YOUR_NAME: g("YOUR_NAME"),
        SUMMARY_LANGUAGE: g("SUMMARY_LANGUAGE"),
        VOCABULARY: g("VOCABULARY"),
        SUMMARY_PROVIDER: g("SUMMARY_PROVIDER"),
        SUMMARY_URL: g("SUMMARY_URL"),
        SUMMARY_MODEL: g("SUMMARY_MODEL"),
        LANGUAGE: g("LANGUAGE"),
        SPEECH_DEVICE: g("SPEECH_DEVICE"),
        KEEP_AUDIO: g("KEEP_AUDIO"),
        DATA_DIR: g("DATA_DIR"),
    };
}

function keyValue() {
    const el = $("#SUMMARY_API_KEY");
    if (!el || locked("SUMMARY_API_KEY") || el.disabled) return null;
    return el.value;
}

async function saveNow() {
    const key = keyValue();
    const a = await api("save_settings", settingsValues(), key);
    if (!a) return null;
    s.settings = a;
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
            body: `${pick("SUMMARY_PROVIDER", "Notes", c.summary_provider, [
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
        ${pick("SPEECH_DEVICE", "Use", c.speech_device, [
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
    ${pick("SUMMARY_PROVIDER", "Who writes them", c.summary_provider, [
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
    ${pick("SPEECH_DEVICE", "Use", c.speech_device, [
        ["cuda", "Graphics card (faster)"],
        ["cpu", "Processor (works anywhere)"],
    ])}
    <p class="soft">${c.speech_ready ? "Docker is running." : "Start Docker Desktop for speech to text."}</p>
    <h2>Recordings</h2>
    ${pick("KEEP_AUDIO", "Keep the audio", c.keep_audio, [
        ["yes", "Yes, so notes can be redone"],
        ["no", "No, delete it after notes"],
    ])}
    ${field("DATA_DIR", "Where files are", c.data_dir)}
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
    await saveNow();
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
    if (e.target.closest("#prefs")) saveNow();
});
