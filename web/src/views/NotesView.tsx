import { addNote, changePage, explain } from "../actions/page";
import { Editable } from "../components/Editable";
import type { NotesPage, NoteView } from "../contract";
import { isFrom } from "../lib/quotes";
import { updatePage, type OpenPage } from "../state";
import { SpokenLine } from "./ConversationView";

/** The notes of a call: what is to be done on the left, and the rest on the right. */
export function NotesView({ open, page }: { open: OpenPage; page: NotesPage }) {
  const [mine, theirs, ...others] = page.headings;
  const isEmpty = !page.notes.length;
  const isPersonal = page.mode === "personal";
  if (isEmpty && page.is_live)
    return (
      <p className="soft" style={{ fontSize: 21 }}>
        Listening. What matters will appear here.
      </p>
    );
  return (
    <>
      {page.unheard && !page.is_improving && (
        <p style={{ marginBottom: 34 }}>
          <span className="hint problem">{page.unheard}</span>
        </p>
      )}
      {!page.is_live && page.opening.length > 0 && (
        <p className="lede">
          {page.opening.map(([text, isMarked]) =>
            isMarked ? <mark key={text}>{text}</mark> : text,
          )}
        </p>
      )}
      {isEmpty && !isPersonal ? (
        <>
          <p className="soft">
            {page.is_improving ? "The notes are being written." : "There are no notes."}
          </p>
          <Add kind="note" label="Add a note" open={open} />
        </>
      ) : (
        <div className="cols">
          <div>
            <Groups names={[mine, theirs]} open={open} page={page} />
            {isPersonal && !page.is_live && (
              <Add kind="task" label="Add something to learn" open={open} />
            )}
          </div>
          <div>
            <Groups names={others} open={open} page={page} />
            <Add kind="note" label={isPersonal ? "Add an idea" : "Add a note"} open={open} />
          </div>
        </div>
      )}
    </>
  );
}

function Groups({ names, open, page }: { names: string[]; open: OpenPage; page: NotesPage }) {
  return names
    .map((name) => ({ name, notes: page.notes.filter((note) => note.group === name) }))
    .filter(({ notes }) => notes.length)
    .map(({ name, notes }) => (
      <section key={name}>
        <h2>{name}</h2>
        {notes.map((note) => (
          <Note
            key={note.id}
            note={note}
            page={page}
            isExplained={open.explained === note.id}
            isFresh={open.fresh.has(note.id)}
            isReached={open.reached === note.id}
          />
        ))}
      </section>
    ));
}

function Note({
  note: { id, content, quotes },
  page,
  isExplained,
  isFresh,
  isReached,
}: {
  note: NoteView;
  page: NotesPage;
  isExplained: boolean;
  isFresh: boolean;
  isReached: boolean;
}) {
  const isLive = page.is_live;
  const task = content.kind === "task" ? content : null;
  const source = page.lines.filter((line) => quotes.some((quote) => isFrom(quote, line)));
  const classes = ["it", !task && "plain", task?.done && "ok", isReached && "at"];
  return (
    <div className={classes.filter(Boolean).join(" ")} data-n={id}>
      {task && (
        <button
          role="checkbox"
          aria-checked={task.done}
          aria-label={`Done: ${task.text}`}
          onClick={() => void changePage("tick", id, !task.done)}
        />
      )}
      <div>
        <Editable
          className="tx"
          label="Note"
          text={content.text}
          isFixed={isLive}
          isMarked={isFresh}
          onSave={async (typed, isChanged) => isChanged && changePage("rewrite", id, typed)}
        />
        {task?.deadline && (
          <>
            {" "}
            <span className="when">
              {isLive && task.earlier_deadline && (
                <>
                  <s>{task.earlier_deadline}</s>{" "}
                </>
              )}
              <Editable
                label="Deadline"
                text={task.deadline}
                isFixed={isLive}
                onSave={async (typed, isChanged) =>
                  isChanged && changePage("set_deadline", id, typed)
                }
              />
            </span>
          </>
        )}
      </div>
      {source.length > 0 ? (
        <button className="why" aria-expanded={isExplained} onClick={() => explain(id)}>
          {isExplained ? "Hide" : "Why?"}
        </button>
      ) : (
        <span />
      )}
      {isExplained && (
        <div className="src">
          {source.map((line) => (
            <SpokenLine
              key={`${line.start} ${line.speaker}`}
              line={line}
              them={page.them}
              notes={[{ id, content, quotes, group: "" }]}
              isFresh
            />
          ))}
        </div>
      )}
    </div>
  );
}

/** A button, which becomes an empty note to type in. */
const Add = ({
  kind,
  label,
  open,
}: {
  kind: "note" | "task";
  label: string;
  open: OpenPage;
}) =>
  open.adding === kind ? (
    <div className="it plain">
      <div className="new-note">
        <Editable
          className="tx"
          label="New note"
          text=""
          hasFocus
          onSave={(typed) => addNote(kind, typed)}
        />
      </div>
    </div>
  ) : (
    <button className="quiet" onClick={() => updatePage(() => ({ adding: kind }))}>
      {label}
    </button>
  );
