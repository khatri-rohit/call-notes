import { useEffect } from "react";
import { useApp } from "../context/AppContext";
import { api } from "../lib/api";
import { esc } from "../lib/utils";
import type { SettingsJson } from "../vite-env.d";

function leavesFromDom(c: SettingsJson) {
  const provider =
    (document.getElementById("SUMMARY_PROVIDER") as HTMLSelectElement | null)
      ?.value || String(c.summary_provider ?? "");
  const model =
    (document.getElementById("SUMMARY_MODEL") as HTMLInputElement | null)?.value ||
    String(c.summary_model ?? "");
  const url =
    (document.getElementById("SUMMARY_URL") as HTMLInputElement | null)?.value ||
    String(c.summary_url ?? "");
  if (provider === "none") return "Nothing leaves this PC.";
  const cloud =
    (provider === "ollama" && model.endsWith("cloud")) ||
    !/localhost|127\.0\.0\.1/.test(url);
  return cloud
    ? "The words, never the sound, go to your notes provider."
    : "Nothing leaves this PC.";
}

export function SettingsView() {
  const { state, patch, toast } = useApp();
  const c = state.settings;
  if (!c) return <p className="soft">Settings could not be loaded.</p>;

  const locked = (name: string) => c.locked?.includes(name) ?? false;

  const saveNow = async () => {
    const g = (id: string) =>
      (document.getElementById(id) as HTMLInputElement | HTMLSelectElement | null)
        ?.value ?? "";
    const keyEl = document.getElementById("SUMMARY_API_KEY") as HTMLInputElement | null;
    const key =
      keyEl && !locked("SUMMARY_API_KEY") && !keyEl.disabled ? keyEl.value : null;
    const values = {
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
    const a = await api("save_settings", toast, values, key);
    if (!a) return;
    patch({ settings: a as SettingsJson });
    if (a.applied === "next") toast("Saved. This call keeps the old settings.");
  };

  useEffect(() => {
    const onChange = (e: Event) => {
      const t = e.target as HTMLElement;
      if (
        t.id === "SUMMARY_PROVIDER" ||
        t.id === "SUMMARY_URL" ||
        t.id === "SUMMARY_MODEL"
      ) {
        const el = document.getElementById("leaves");
        if (el) el.textContent = leavesFromDom(c);
      }
      if (t.closest("#prefs")) void saveNow();
    };
    document.addEventListener("change", onChange);
    return () => document.removeEventListener("change", onChange);
  });

  return (
    <>
      <h1>Settings</h1>
      <form className="form" id="prefs">
        <h2>You</h2>
        <label>
          Your name
          <input id="YOUR_NAME" defaultValue={String(c.your_name ?? "")} disabled={locked("YOUR_NAME")} />
        </label>
        <label>
          Language of the notes
          <input
            id="SUMMARY_LANGUAGE"
            defaultValue={String(c.summary_language ?? "")}
            disabled={locked("SUMMARY_LANGUAGE")}
          />
        </label>
        <label>
          Words that are often misheard, separated by commas
          <input id="VOCABULARY" defaultValue={String(c.vocabulary ?? "")} disabled={locked("VOCABULARY")} />
        </label>
        <h2>Notes</h2>
        <label>
          Who writes them
          <select id="SUMMARY_PROVIDER" disabled={locked("SUMMARY_PROVIDER")} defaultValue={String(c.summary_provider ?? "")}>
            <option value="ollama">Ollama on this PC</option>
            <option value="openai">A provider with an API key</option>
            <option value="none">Nobody for now</option>
          </select>
        </label>
        <label>
          Address
          <input id="SUMMARY_URL" defaultValue={String(c.summary_url ?? "")} disabled={locked("SUMMARY_URL")} />
        </label>
        <label>
          Model
          <input id="SUMMARY_MODEL" defaultValue={String(c.summary_model ?? "")} disabled={locked("SUMMARY_MODEL")} />
        </label>
        <label>
          API key
          <input
            id="SUMMARY_API_KEY"
            type="password"
            autoComplete="off"
            placeholder={c.has_api_key ? "Already saved" : ""}
            disabled={locked("SUMMARY_API_KEY")}
          />
        </label>
        <p className="soft" id="leaves">
          {esc(leavesFromDom(c))}
        </p>
        <p>
          <button type="button" id="test-notes" className="quiet">
            Test
          </button>{" "}
          <span className="soft" id="test-out" />
        </p>
        <h2>Speech</h2>
        <label>
          Spoken language, such as en or hi. Blank = detect
          <input id="LANGUAGE" defaultValue={String(c.language ?? "")} disabled={locked("LANGUAGE")} />
        </label>
        <label>
          Use
          <select id="SPEECH_DEVICE" disabled={locked("SPEECH_DEVICE")} defaultValue={String(c.speech_device ?? "")}>
            <option value="cuda">Graphics card (faster)</option>
            <option value="cpu">Processor (works anywhere)</option>
          </select>
        </label>
        <p className="soft">
          {c.speech_ready ? "Docker is running." : "Start Docker Desktop for speech to text."}
        </p>
        <h2>Recordings</h2>
        <label>
          Keep the audio
          <select id="KEEP_AUDIO" disabled={locked("KEEP_AUDIO")} defaultValue={String(c.keep_audio ?? "")}>
            <option value="yes">Yes, so notes can be redone</option>
            <option value="no">No, delete it after notes</option>
          </select>
        </label>
        <label>
          Where files are
          <input id="DATA_DIR" defaultValue={String(c.data_dir ?? "")} disabled={locked("DATA_DIR")} />
        </label>
        {c.in_call ? (
          <p className="soft">A change applies to the next call.</p>
        ) : null}
      </form>
    </>
  );
}