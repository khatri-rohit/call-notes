import { useLayoutEffect, useRef, type ReactNode } from "react";
import { showConversation } from "../actions/page";
import { Marked } from "../components/Marked";
import type { NoteId, NotesPage, NoteView, Speaker, Utterance } from "../contract";
import { swipe } from "../lib/motion";
import { isFrom, markQuotes } from "../lib/quotes";

/** Everything that was said, with the notes beside the words that they came from. */
export function ConversationView({
  page,
  fresh,
}: {
  page: NotesPage;
  fresh: ReadonlySet<NoteId>;
}) {
  if (!page.lines.length && !page.changes.length)
    return <p className="soft">Nothing was said yet.</p>;
  const lines = page.lines.map((line) => {
    const beside = page.notes.filter(({ quotes }) => quotes[0] && isFrom(quotes[0], line));
    return {
      at: line.start,
      row: (
        <SpokenLine
          key={`${line.start} ${line.speaker} ${line.text}`}
          line={line}
          them={page.them}
          notes={page.notes}
          isFresh={beside.some((note) => fresh.has(note.id))}
        >
          <NotesBeside notes={beside} />
        </SpokenLine>
      ),
    };
  });
  const changes = page.changes.map(({ at, text }) => ({
    at,
    row: (
      <p key={`${at} ${text}`} className="sw">
        {text}
      </p>
    ),
  }));
  return <div>{[...lines, ...changes].sort((a, b) => a.at - b.at).map(({ row }) => row)}</div>;
}

const nameOf = (speaker: Speaker, them: string) => (speaker === "Me" ? "Me" : them);

/** One spoken line. The words that notes came from are marked, with a movement if fresh. */
export function SpokenLine({
  line,
  them,
  notes,
  isFresh,
  children,
}: {
  line: Utterance;
  them: string;
  notes: NoteView[];
  isFresh: boolean;
  children?: ReactNode;
}) {
  const words = useRef<HTMLQuoteElement>(null);
  const parts = markQuotes(line, notes);
  useLayoutEffect(() => {
    if (isFresh) words.current?.querySelectorAll("mark").forEach(swipe);
  }, [isFresh]);
  return (
    <div className={parts.some((part) => part.isMarked) ? "row has" : "row"}>
      <span className="n">{nameOf(line.speaker, them)}</span>
      <q ref={words}>
        <Marked parts={parts} />
      </q>
      {children}
    </div>
  );
}

const NotesBeside = ({ notes }: { notes: NoteView[] }) => (
  <div className="side">
    {notes.map(({ id, group, content }) => (
      <div key={id} data-n={id} onClick={() => showConversation(false)}>
        {content.kind === "question" && content.is_answered ? (
          <s>{content.text}</s>
        ) : (
          content.text
        )}
        <small>
          {group}
          {content.kind === "task" && content.deadline && `, ${content.deadline}`}
        </small>
      </div>
    ))}
  </div>
);
