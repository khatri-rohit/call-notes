import { ask } from "../python";
import { current, update } from "../state";
import { notify } from "../toast";
import { go } from "./go";
import { openStart } from "./start";

const KEY = "SUMMARY_API_KEY";

export async function openSettings() {
  const settings = await ask("settings_page");
  if (settings) go({ kind: "settings", settings });
}

export async function saveSetting(name: string, value: string) {
  // The saved key is never shown, so a blank field does not mean that it should go.
  if (name === KEY && !value) return;
  const saved =
    name === KEY
      ? await ask("save_settings", {}, value)
      : await ask("save_settings", { [name]: value }, null);
  if (!saved) return;
  const { view } = current();
  if (view && "settings" in view) update({ view: { ...view, settings: saved.settings } });
  notify(saved.applied === "now" ? "Saved" : "Saved. This call keeps the old settings.");
}

/** Remember that the first start is done, also if nothing was changed. */
export async function finishSetup() {
  if (await ask("save_settings", {}, null)) await openStart();
}

export function goToStep(step: number) {
  const { view } = current();
  if (view?.kind === "setup") update({ view: { ...view, step } });
}
