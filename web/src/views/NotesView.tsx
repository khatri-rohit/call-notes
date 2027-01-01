import { useRef } from "react";
import { moveNote, sectionsOf, stepNote, stepSection } from "../actions/move";
import { addNote, changePage, explain, removeNote } from "../actions/page";
import { Editable } from "../components/Editable";
import { Handle } from "../components/Handle";
import { Updating } from "../components/Updating";
import type { NoteId, NotesPage, NoteView } from "../contract";
import { startDrag, type Drop } from "../lib/drag";
import { isFrom } from "../lib/quotes";
import { updatePage, type OpenPage } from "../state";
import { SpokenLine } from "./ConversationView";

/** The notes of a call: what is to be done on the left, and the rest on the right. */
export function NotesView({
  open,
  page,
  locked,
}: {
  open: OpenPage;
  page: NotesPage;
  /** The headings whose notes a request is changing now. */
  locked: readonly string[];
}) {
  const isEmpty = !page.notes.length;
  const isPersonal = page.mode === "personal";
  // While something is dragged, empty sections show that it can go there too.
  const sections = sectionsOf(page).filter(
    ({ name, notes }) => open.isMoving || notes.length || locked.includes(name),
  );
  const left = page.headings.slice(0, 2);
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
            <Groups
              sections={sections.filter(({ name }) => left.includes(name))}
              open={open}
              page={page}
              locked={locked}
            />
            {isPersonal && !page.is_live && (
              <Add kind="task" label="Add something to learn" open={open} />
            )}
          </div>
          <div>
            <Groups
              sections={sections.filter(({ name }) => !left.includes(name))}
              open={open}
              page={page}
              locked={locked}
            />
            <Add kind="note" label={isPersonal ? "Add an idea" : "Add a note"} open={open} />
          </div>
        </div>
      )}
    </>
  );
}

type Section = ReturnType<typeof sectionsOf>[number];

function Groups({
  sections,
  open,
  page,
  locked,
}: {
  sections: Section[];
  open: OpenPage;
  page: NotesPage;
  locked: readonly string[];
}) {
  const shown = sectionsOf(page).filter(({ notes }) => notes.length);
  return sections.map(({ name, notes }) => (
    <section key={name} data-group={name}>
      <div className="title">
        <h2>{name}</h2>
        {locked.includes(name) && <Updating />}
        {!page.is_live && !locked.includes(name) && notes.length > 0 && shown.length > 1 && (
          <SectionButtons
            page={page}
            name={name}
            isFirst={shown[0].name === name}
            isLast={shown.at(-1)?.name === name}
          />
        )}
      </div>
      <div
        className={locked.includes(name) ? "card locked" : "card"}
        aria-busy={locked.includes(name)}
        inert={locked.includes(name)}
      >
        {!notes.length && (
          <p className="soft drop-here">{locked.includes(name) ? "Writing" : "Drop here"}</p>
        )}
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
      </div>
    </section>
  ));
}

const SectionButtons = ({
  page,
  name,
  isFirst,
  isLast,
}: {
  page: NotesPage;
  name: string;
  isFirst: boolean;
  isLast: boolean;
}) => (
  <span className="steps">
    {([-1, 1] as const).map((step) => (
      <button
        key={step}
        aria-label={`Move the section ${name} ${step < 0 ? "up" : "down"}`}
        title={
          step < 0
            ? "Move this section up, on every page"
            : "Move this section down, on every page"
        }
        disabled={step < 0 ? isFirst : isLast}
        onClick={() => void stepSection(page, name, step)}
      >
        <svg viewBox="0 0 16 10" width="14" height="9" aria-hidden="true">
          <path d={step < 0 ? "M1.5 8.5 8 2l6.5 6.5" : "M1.5 1.5 8 8l6.5-6.5"} />
        </svg>
      </button>
    ))}
  </span>
);

/** Move a note to where it was dropped: beside another one, or into an empty section. */
function dropNote(page: NotesPage, id: NoteId, { element, side }: Drop) {
  const name = element.closest<HTMLElement>("section")?.dataset.group;
  const section = sectionsOf(page).find((candidate) => candidate.name === name);
  if (!section) return;
  const at = section.notes.findIndex((note) => note.id === element.dataset.n);
  const before = side === "inside" ? undefined : section.notes[side === "after" ? at + 1 : at];
  void moveNote(page, id, section.name, before?.id ?? null);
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
  const box = useRef<HTMLDivElement>(null);
  const task = content.kind === "task" ? content : null;
  const source = page.lines.filter((line) => quotes.some((quote) => isFrom(quote, line)));
  const classes = ["it", !task && "plain", task?.done && "ok", isReached && "at"];
  return (
    <div ref={box} className={classes.filter(Boolean).join(" ")} data-n={id}>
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
          onSave={async (typed, isChanged) => {
            if (!isChanged) return;
            if (typed) await changePage("rewrite", id, typed);
            else await removeNote(id);
          }}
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
      <div className="tools">
        {source.length > 0 && (
          <button className="why" aria-expanded={isExplained} onClick={() => explain(id)}>
            {isExplained ? "Hide" : "Why?"}
          </button>
        )}
        {!isLive && (
          <>
            <button
              className="why"
              aria-label={`Remove note: ${content.text}`}
              onClick={() => void removeNote(id)}
            >
              Remove
            </button>
            <Handle
              label={content.text}
              onStep={(step) => void stepNote(page, id, step)}
              onDrag={(event) =>
                startDrag(event, {
                  source: box.current,
                  items: ".it[data-n]",
                  zones: "section[data-group]",
                  label: content.text,
                  onStart: () => updatePage(() => ({ isMoving: true })),
                  onEnd: () => updatePage(() => ({ isMoving: false })),
                  onDrop: (drop) => dropNote(page, id, drop),
                })
              }
            />
          </>
        )}
      </div>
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
