import { choose, type Part } from "../actions/start";
import type { StartPage } from "../contract";

const BROWSERS = /^(arc|brave|chrome|firefox|msedge|opera|vivaldi)$/i;

const appName = (name: string) =>
  BROWSERS.test(name) ? `${name} (every open tab)` : name || "any app (all sound)";

type Option = { value: string; text: string };

function Choice({
  part,
  label,
  value,
  options,
}: {
  part: Part;
  label: string;
  value: string;
  options: Option[];
}) {
  return (
    <select
      id={part}
      aria-label={label}
      value={value}
      onChange={(event) => void choose(part, event.currentTarget.value)}
    >
      {options.map((option) => (
        <option key={option.value} value={option.value}>
          {option.text}
        </option>
      ))}
    </select>
  );
}

/** The devices, with the one that Windows uses first. */
function deviceOptions(names: string[], standard: string): Option[] {
  const options = names.map((name) => ({ value: name, text: name }));
  return standard ? [{ value: "", text: `${standard}, same as Windows` }, ...options] : options;
}

/** What is recorded, as one sentence whose parts can be changed. */
export function StartSentence({ prefix, start }: { prefix: string; start: StartPage }) {
  const apps = [...start.apps, ""].map((name) => ({ value: name, text: appName(name) }));
  return (
    <p className="ask">
      {prefix} <Choice part="app" label="App to record" value={start.app} options={apps} />
      {!start.app && (
        <>
          {" "}
          through my{" "}
          <Choice
            part="speaker"
            label="Speaker"
            value={start.follows_speaker ? "" : start.speaker}
            options={deviceOptions(start.speakers, start.default_speaker)}
          />
        </>
      )}{" "}
      with my{" "}
      <Choice
        part="microphone"
        label="Microphone"
        value={start.follows_microphone ? "" : start.microphone}
        options={deviceOptions(start.microphones, start.default_microphone)}
      />
    </p>
  );
}
