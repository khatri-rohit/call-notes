import { esc } from "../lib/utils";
import type { StartJson } from "../vite-env.d";

const BROWSERS = /^(arc|brave|chrome|firefox|msedge|opera|vivaldi)$/i;

function appName(name: string) {
  return name
    ? BROWSERS.test(name)
      ? `${name} (every open tab)`
      : name
    : "any app (all sound)";
}

function pickApp(c: StartJson) {
  return (
    <select id="app" aria-label="App to record" defaultValue={c.app}>
      {c.apps.map((a) => (
        <option key={a} value={a}>
          {appName(a)}
        </option>
      ))}
      <option value="">{appName("")}</option>
    </select>
  );
}

function pickDevice(part: "speaker" | "microphone", label: string, c: StartJson) {
  const follows = c[`follows_${part}` as const];
  const standard = c[`default_${part}` as const];
  const list = c[`${part}s` as const] as string[];
  const current = c[part];
  const value = follows ? "" : current;
  return (
    <select id={part} aria-label={label} defaultValue={value}>
      {standard ? (
        <option value="">{`${standard}, same as Windows`}</option>
      ) : null}
      {list.map((d) => (
        <option key={d} value={d}>
          {d}
        </option>
      ))}
    </select>
  );
}

export function StartSentence({
  prefix,
  start,
}: {
  prefix: string;
  start: StartJson;
}) {
  return (
    <p className="ask">
      {prefix}{" "}
      {pickApp(start)}
      {!start.app ? (
        <>
          {" "}
          through my {pickDevice("speaker", "Speaker", start)} with my{" "}
          {pickDevice("microphone", "Microphone", start)}
        </>
      ) : null}
    </p>
  );
}

export function UsingPanel({
  start,
  trouble,
}: {
  start: StartJson;
  trouble: string;
}) {
  return (
    <div id="now">
      <div className="wrap">
        <StartSentence prefix="Recording" start={start} />
        <p className="soft">
          {esc(
            trouble ||
              "Changes apply at once, and the call keeps recording.",
          )}
        </p>
      </div>
    </div>
  );
}