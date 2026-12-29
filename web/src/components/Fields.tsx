import { useEffect, useRef, useState, type ReactNode } from "react";
import { saveSetting } from "../actions/settings";
import type { SettingsPage } from "../contract";
import { ask } from "../python";

type Setting = { name: string; label: string; settings: SettingsPage };

const isLocked = ({ name, settings }: Setting) => settings.locked.includes(name);

const Label = (setting: Setting) => (
  <>
    {setting.label}{" "}
    {isLocked(setting) && <span className="soft">Set by an environment variable</span>}
  </>
);

/** A setting that is typed. */
export const Field = ({ value, ...setting }: Setting & { value: string }) => (
  <label>
    <Label {...setting} />
    <input
      name={setting.name}
      defaultValue={value}
      disabled={isLocked(setting)}
      autoComplete="off"
    />
  </label>
);

/** A setting with a few possible values. */
export const Choice = ({
  value,
  options,
  ...setting
}: Setting & { value: string; options: Record<string, string> }) => (
  <label>
    <Label {...setting} />
    <select name={setting.name} defaultValue={value} disabled={isLocked(setting)}>
      {Object.entries(options).map(([option, text]) => (
        <option key={option} value={option}>
          {text}
        </option>
      ))}
    </select>
  </label>
);

const KeyField = ({ settings }: { settings: SettingsPage }) => {
  const setting = { name: "SUMMARY_API_KEY", label: "API key", settings };
  return (
    <label>
      <Label {...setting} />
      <input
        name={setting.name}
        type="password"
        autoComplete="off"
        placeholder={settings.has_api_key ? "Already saved" : ""}
        disabled={isLocked(setting)}
      />
    </label>
  );
};

/** Asks whether the notes model answers. */
function TestButton() {
  const [result, setResult] = useState("");
  const test = async () => setResult((await ask("test_notes"))?.text ?? "");
  return (
    <p>
      <button type="button" className="quiet" onClick={() => void test()}>
        Test
      </button>{" "}
      <span className="soft">{result}</span>
    </p>
  );
}

/** A form that saves each setting as soon as the user leaves it. */
export function SettingsForm({
  children,
  onEnter,
}: {
  children: ReactNode;
  onEnter?: () => void;
}) {
  const form = useRef<HTMLFormElement>(null);
  // The browser's own event: React's comes with every letter.
  useEffect(() => {
    const onChange = ({ target }: Event) => {
      if (target instanceof HTMLInputElement || target instanceof HTMLSelectElement)
        void saveSetting(target.name, target.value);
    };
    const element = form.current;
    element?.addEventListener("change", onChange);
    return () => element?.removeEventListener("change", onChange);
  }, []);
  return (
    <form
      ref={form}
      className="form"
      onSubmit={(event) => {
        event.preventDefault(); // or the page would load again
        onEnter?.();
      }}
    >
      {children}
    </form>
  );
}

const PROVIDERS = {
  ollama: "Ollama on this PC",
  openai: "A provider with an API key",
  none: "Nobody for now",
};

const DEVICES = {
  cuda: "Graphics card (faster)",
  cpu: "Processor (works anywhere)",
};

/** Everything about who writes the notes. */
export const NotesModel = ({ settings }: { settings: SettingsPage }) => (
  <>
    <Choice
      name="SUMMARY_PROVIDER"
      label="Who writes the notes"
      value={settings.summary_provider}
      options={PROVIDERS}
      settings={settings}
    />
    <Field
      name="SUMMARY_URL"
      label="Address"
      value={settings.summary_url}
      settings={settings}
    />
    <Field
      name="SUMMARY_MODEL"
      label="Model"
      value={settings.summary_model}
      settings={settings}
    />
    <KeyField settings={settings} />
    <p className="soft">
      {settings.is_cloud
        ? "The words, never the sound, go to your notes provider."
        : "Nothing leaves this PC."}
    </p>
    <TestButton />
  </>
);

/** Everything about how speech is recognised. */
export const SpeechFields = ({ settings }: { settings: SettingsPage }) => (
  <>
    <Choice
      name="SPEECH_DEVICE"
      label="Use"
      value={settings.speech_device}
      options={DEVICES}
      settings={settings}
    />
    <Field
      name="LANGUAGE"
      label="Spoken language, such as en or hi. Blank = detect"
      value={settings.language}
      settings={settings}
    />
  </>
);
