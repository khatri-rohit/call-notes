import { esc } from "../../lib/utils";
import type { LineJson, NoteJson, PageJson, QuoteJson } from "../../vite-env.d";

function isFrom(quote: QuoteJson, line: LineJson) {
  return quote.at === line.start && quote.speaker === line.speaker;
}

function said(line: LineJson, notes: NoteJson[]) {
  const t = line.text;
  const spans: [number, number][] = [];
  for (const n of notes)
    for (const q of n.quotes) {
      const at = isFrom(q, line) ? t.indexOf(q.text) : -1;
      if (at >= 0) spans.push([at, at + q.text.length]);
    }
  spans.sort((a, b) => a[0] - b[0]);
  let end = 0;
  const parts: { html: string; marked: boolean }[] = [];
  for (let i = 0; i < spans.length; i++) {
    let [a, b] = spans[i];
    while (i + 1 < spans.length && spans[i + 1][0] <= b)
      b = Math.max(b, spans[++i][1]);
    if (end < a) parts.push({ html: esc(t.slice(end, a)), marked: false });
    parts.push({ html: esc(t.slice(a, b)), marked: true });
    end = b;
  }
  if (end < t.length) parts.push({ html: esc(t.slice(end)), marked: false });
  const hasMark = parts.some((p) => p.marked);
  return { parts, hasMark };
}

function name(speaker: string, page: PageJson) {
  return speaker === "Me" ? "Me" : page.them;
}

export function ConversationRow({
  line,
  page,
  notes,
  withSide,
}: {
  line: LineJson;
  page: PageJson;
  notes: NoteJson[];
  withSide: boolean;
}) {
  const { parts, hasMark } = said(line, notes);
  const beside = withSide
    ? notes.filter((n) => n.quotes[0] && isFrom(n.quotes[0], line))
    : [];

  return (
    <div className={`row ${hasMark ? "has" : ""}`}>
      <span className="n">{esc(name(line.speaker, page))}</span>
      <q>
        {parts.map((p, i) =>
          p.marked ? (
            <mark key={i}>{p.html}</mark>
          ) : (
            <span key={i}>{p.html}</span>
          ),
        )}
      </q>
      {withSide ? (
        <div className="side">
          {beside.map((n) => (
            <div key={n.id} data-n={n.id}>
              {n.group === "Answered" ? (
                <s>{esc(n.content.text ?? "")}</s>
              ) : (
                esc(n.content.text ?? "")
              )}
              <small>
                {esc(n.group)}
                {n.content.deadline ? `, ${esc(n.content.deadline)}` : ""}
              </small>
            </div>
          ))}
        </div>
      ) : null}
    </div>
  );
}