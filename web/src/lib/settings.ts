type Field = HTMLInputElement | HTMLSelectElement | null;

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

const field = (id: string) => document.getElementById(id) as Field;

/** Only what the page shows and may change. The first start shows a few at a time, and a
 * blank for each of the others would replace what is saved. */
export function settingsValues(): Record<string, string> {
  const values: Record<string, string> = {};
  for (const id of SETTINGS) {
    const el = field(id);
    if (el && !el.disabled) values[id] = el.value;
  }
  return values;
}

/** Blank means "leave the saved key alone", because the field never shows it. */
export function keyValue(): string | null {
  return field("SUMMARY_API_KEY")?.value || null;
}
