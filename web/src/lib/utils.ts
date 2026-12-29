/** Whether the user asked Windows for fewer movements. */
export const calm = () => matchMedia("(prefers-reduced-motion:reduce)").matches;

/** Write a time as 4:05 or 1:04:05. */
export function clockTime(seconds: number) {
  const twoDigits = (value: number) => String(Math.floor(value)).padStart(2, "0");
  const minutes = seconds / 60;
  if (minutes < 60) return `${Math.floor(minutes)}:${twoDigits(seconds % 60)}`;
  return `${Math.floor(minutes / 60)}:${twoDigits(minutes % 60)}:${twoDigits(seconds % 60)}`;
}

export const amount = (value: number) =>
  value.toLocaleString("en", { maximumFractionDigits: 2 });

export type Part = { text: string; isMarked: boolean };

/** Cut a text into the parts that a search matches, and those between them. */
export function markWords(text: string, search: string): Part[] {
  const words = search
    .split(/\s+/)
    .filter(Boolean)
    .map((word) => word.replace(/[.*+?^${}()|[\]\\]/g, "\\$&"));
  if (!words.length) return [{ text, isMarked: false }];
  // Splitting at a group keeps what matched, at every second place.
  return text
    .split(new RegExp(`(${words.join("|")})`, "gi"))
    .map((part, index) => ({ text: part, isMarked: index % 2 === 1 }));
}
