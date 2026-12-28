import { useApp } from "../../context/AppContext";
import { esc } from "../../lib/utils";
import type { LineJson, NoteJson, PageJson, QuoteJson } from "../../vite-env.d";
import { ConversationRow } from "./ConversationRow";

const isTask = (n: NoteJson) => n.content.kind === "task";

function isFrom(quote: QuoteJson, line: LineJson) {
  return quote.at === line.start && quote.speaker === line.speaker;
}

function NoteItem({
  n,
  page,
  isOpen,
  isFresh,
  isAt,
  live,
  onToggleWhy,
  onTick,
}: {
  n: NoteJson;
  page: PageJson;
  isOpen: boolean;
  isFresh: boolean;
  isAt: boolean;
  live: boolean;
  onToggleWhy: () => void;
  onTick: () => void;
}) {
  const text = n.content.text ?? "";
  const source = page.lines.filter((l) => n.quotes.some((q) => isFrom(q, l)));

  return (
    <div
      className={`it ${isTask(n) ? "" : "plain"} ${n.content.done ? "ok" : ""}${isAt ? " at" : ""}`}
      data-n={n.id}
    >
      {isTask(n) ? (
        <button
          type="button"
          role="checkbox"
          aria-checked={n.content.done ? "true" : "false"}
          aria-label={`Done: ${text}`}
          onClick={onTick}
        />
      ) : null}
      <div>
        <span
          className="tx"
          contentEditable={live ? undefined : "plaintext-only"}
          suppressContentEditableWarning
          spellCheck={false}
          data-edit="note"
        >
          {isFresh ? <mark className="f">{esc(text)}</mark> : esc(text)}
        </span>
        {n.content.deadline ? (
          <>
            {" "}
            <span className="when">
              {n.content.earlier_deadline && live ? (
                <s>{esc(n.content.earlier_deadline)}</s>
              ) : null}{" "}
              <span
                contentEditable={live ? undefined : "plaintext-only"}
                suppressContentEditableWarning
                data-edit="deadline"
              >
                {esc(n.content.deadline)}
              </span>
            </span>
          </>
        ) : null}
      </div>
      {source.length ? (
        <button
          type="button"
          className="why"
          aria-expanded={isOpen}
          onClick={onToggleWhy}
        >
          {isOpen ? "Hide" : "Why?"}
        </button>
      ) : (
        <span />
      )}
      {isOpen ? (
        <div className="src">
          {source.map((l) => (
            <ConversationRow
              key={`${l.start}-${l.speaker}`}
              line={l}
              page={page}
              notes={[n]}
              withSide={false}
            />
          ))}
        </div>
      ) : null}
    </div>
  );
}

export function CallNotes() {
  const { state, patch, change } = useApp();
  const p = state.page;
  if (!p) return null;
  const live = !!p.is_live;
  const [mine, theirs, ...rest] = p.headings;

  const groups = (names: string[]) =>
    names.map((h) => {
      const notes = p.notes.filter((n) => n.group === h);
      if (!notes.length) return null;
      return (
        <section key={h}>
          <h2>{esc(h)}</h2>
          {notes.map((n) => (
            <NoteItem
              key={n.id}
              n={n}
              page={p}
              isOpen={state.openWhy === n.id}
              isFresh={state.fresh.has(n.id)}
              isAt={
                state.noteAt >= 0 && p.notes[state.noteAt]?.id === n.id
              }
              live={live}
              onToggleWhy={() => {
                patch({
                  openWhy: state.openWhy === n.id ? null : n.id,
                  fresh: new Set(),
                });
              }}
              onTick={() => void change("tick", n.id, !n.content.done)}
            />
          ))}
        </section>
      );
    });

  const unheard =
    p.unheard && !p.is_improving ? (
      <p style={{ marginBottom: 34 }}>
        <span className="hint problem">{esc(p.unheard)}</span>
      </p>
    ) : null;

  if (!p.notes.length) {
    return live ? (
      <p className="soft" style={{ fontSize: 21 }}>
        Listening. What matters will appear here.
      </p>
    ) : (
      <>
        {unheard}
        <p className="soft">
          {p.is_improving ? "The notes are being written." : "There are no notes."}
        </p>
        <button type="button" className="quiet" id="add-note">
          Add a note
        </button>
      </>
    );
  }

  const lede = p.opening?.length ? (
    <p className="lede">
      {p.opening.map(([text, marked], i) =>
        marked ? <mark key={i}>{esc(text)}</mark> : <span key={i}>{esc(text)}</span>,
      )}
    </p>
  ) : null;

  return (
    <>
      {unheard}
      {live ? null : lede}
      <div className="cols">
        <div>{groups([mine, theirs])}</div>
        <div>
          {groups(rest)}
          <button type="button" className="quiet" id="add-note">
            Add a note
          </button>
        </div>
      </div>
    </>
  );
}

export function CallConversation() {
  const { state } = useApp();
  const p = state.page;
  if (!p) return null;
  const rows = p.lines.map((l, i) => ({ at: l.start, el: <ConversationRow key={i} line={l} page={p} notes={p.notes} withSide /> }));
  const all = [
    ...rows,
    ...p.changes.map((c) => ({
      at: c.at,
      el: (
        <p key={`sw-${c.at}`} className="sw">
          {esc(c.text)}
        </p>
      ),
    })),
  ].sort((a, b) => a.at - b.at);

  if (!all.length) return <p className="soft">Nothing was said yet.</p>;
  return <div>{all.map((r) => r.el)}</div>;
}