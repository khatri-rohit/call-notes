import { useApp } from "../context/AppContext";
import { esc } from "../lib/utils";
import type { SettingsJson } from "../vite-env.d";

function leavesPc(c: SettingsJson) {
  const provider = String(c.summary_provider ?? "");
  const model = String(c.summary_model ?? "");
  const url = String(c.summary_url ?? "");
  if (provider === "none") return "Nothing leaves this PC.";
  const cloud =
    (provider === "ollama" && model.endsWith("cloud")) ||
    !/localhost|127\.0\.0\.1/.test(url);
  return cloud
    ? "The words, never the sound, go to your notes provider."
    : "Nothing leaves this PC.";
}

export function SetupView() {
  const { state } = useApp();
  const c = state.settings;
  const step = state.setupStep;
  if (!c) return <p className="soft">Settings could not be loaded.</p>;

  const locked = (name: string) => c.locked?.includes(name) ?? false;

  const steps = [
    {
      title: "Your name",
      body: (
        <>
          <label>
            As people say it on calls
            {locked("YOUR_NAME") ? (
              <>
                {" "}
                <span className="soft">Set in .env</span>
              </>
            ) : null}
            <input
              id="YOUR_NAME"
              defaultValue={String(c.your_name ?? "")}
              disabled={locked("YOUR_NAME")}
            />
          </label>
          <p className="soft">
            So “Sam will do it” becomes your task. You can skip this.
          </p>
        </>
      ),
    },
    {
      title: "Who writes the notes",
      body: (
        <>
          <label>
            Notes
            <select
              id="SUMMARY_PROVIDER"
              disabled={locked("SUMMARY_PROVIDER")}
              defaultValue={String(c.summary_provider ?? "")}
            >
              <option value="ollama">Ollama on this PC</option>
              <option value="openai">A provider with an API key</option>
              <option value="none">Nobody for now</option>
            </select>
          </label>
          <label>
            Address
            <input
              id="SUMMARY_URL"
              defaultValue={String(c.summary_url ?? "")}
              disabled={locked("SUMMARY_URL")}
            />
          </label>
          <label>
            Model
            <input
              id="SUMMARY_MODEL"
              defaultValue={String(c.summary_model ?? "")}
              disabled={locked("SUMMARY_MODEL")}
            />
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
            {esc(leavesPc(c))}
          </p>
          <p>
            <button type="button" id="test-notes" className="quiet">
              Test
            </button>{" "}
            <span className="soft" id="test-out" />
          </p>
        </>
      ),
    },
    {
      title: "Speech",
      body: (
        <>
          <p className="soft">
            {c.speech_ready
              ? "Docker is running and speech to text answers."
              : "Start Docker Desktop, then come back. You can skip this and start a call later."}
          </p>
          <label>
            Use
            <select
              id="SPEECH_DEVICE"
              disabled={locked("SPEECH_DEVICE")}
              defaultValue={String(c.speech_device ?? "")}
            >
              <option value="cuda">Graphics card (faster)</option>
              <option value="cpu">Processor (works anywhere)</option>
            </select>
          </label>
          <label>
            Spoken language, such as en or hi. Blank = detect
            <input
              id="LANGUAGE"
              defaultValue={String(c.language ?? "")}
              disabled={locked("LANGUAGE")}
            />
          </label>
        </>
      ),
    },
  ];

  const now = steps[step];

  return (
    <>
      <h1>{esc(now.title)}</h1>
      <form key={step} id="setup" className="form">
        {now.body}
        <div className="go">
          <button type="button" className="btn" id="setup-next">
            {step < 2 ? "Next" : "Done"}
          </button>
          <button type="button" className="quiet" id="setup-skip">
            Skip
          </button>
        </div>
      </form>
    </>
  );
}