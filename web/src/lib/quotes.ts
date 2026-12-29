import type { NoteView, Quote, Utterance } from "../contract";
import type { Part } from "./utils";

export const isFrom = (quote: Quote, line: Utterance) =>
  quote.at === line.start && quote.speaker === line.speaker;

/** Cut a spoken line into the words that notes came from, and those between them. */
export function markQuotes({ text, ...line }: Utterance, notes: NoteView[]): Part[] {
  const spans = notes
    .flatMap((note) => note.quotes)
    .filter((quote) => isFrom(quote, { text, ...line }) && text.includes(quote.text))
    .map((quote) => ({ from: text.indexOf(quote.text), length: quote.text.length }))
    .sort((one, other) => one.from - other.from);
  const parts: Part[] = [];
  let end = 0;
  for (const { from, length } of spans) {
    if (from + length <= end) continue; // inside the words before it
    if (from > end) parts.push({ text: text.slice(end, from), isMarked: false });
    parts.push({ text: text.slice(Math.max(from, end), from + length), isMarked: true });
    end = from + length;
  }
  return [...parts, { text: text.slice(end), isMarked: false }].filter((part) => part.text);
}
