import { useEffect, useState, type MouseEvent } from "react";
import { canAsk, choosePart } from "../actions/line";
import {
  changePage,
  copyPageToOther,
  deletePage,
  movePage,
  otherMode,
  showPass,
} from "../actions/page";
import { Editable } from "../components/Editable";
import type { NotesPage, OtherPage } from "../contract";
import { inWork, nameOf, useAppState, type OpenPage } from "../state";
import { BlockView } from "./BlockView";
import { ConversationView } from "./ConversationView";
import { NotesView } from "./NotesView";

export function PageView({ open }: { open: OpenPage }) {
  const { page } = open;
  return (
    <main key={page.id} onClick={page.state === "page" ? chooseBlock : undefined}>
      <div className="wrap" id="p">
        {page.state === "page" ? (
          <Notes open={open} page={page} />
        ) : (
          <ReadOnly page={page} progress={open.progress} />
        )}
      </div>
    </main>
  );
}

/** Choose the block that was clicked, or none beside them. A diagram chooses its boxes. */
function chooseBlock({ target }: MouseEvent) {
  if (!canAsk() || !(target instanceof Element) || target.closest(".node,button")) return;
  choosePart(target.closest<HTMLElement>(".blk")?.dataset.b ?? null);
}

function Notes({ open, page }: { open: OpenPage; page: NotesPage }) {
  const isLive = page.is_live;
  const title = nameOf(page);
  const { block: lockedBlock, groups: lockedGroups } = inWork(page, useAppState().work);
  return (
    <>
      <Editable
        as="h1"
        label="Title"
        text={isLive ? (page.mode === "personal" ? "Your lesson" : "Your call") : title}
        isFixed={isLive}
        onSave={async (typed, isChanged) => isChanged && changePage("rename", typed)}
      />
      <p className="meta">{page.is_call ? <CallDetails page={page} /> : page.when}</p>
      {open.pass && (
        <p className="soft pass">
          {open.pass.summary}{" "}
          <button className="quiet" onClick={showPass}>
            Show
          </button>
        </p>
      )}
      {open.isConversation ? (
        <ConversationView page={page} fresh={open.fresh} />
      ) : (
        <>
          {(page.is_call || page.mode === "personal" || page.notes.length > 0) && (
            <NotesView open={open} page={page} locked={lockedGroups} />
          )}
          <div id="blocks">
            {page.blocks.map((block) => (
              <BlockView
                key={block.id}
                page={page}
                block={block}
                isLocked={block.id === lockedBlock}
                chosen={open.selection?.block === block.id ? open.selection : null}
                changed={open.changed?.id === block.id ? open.changed : null}
              />
            ))}
          </div>
          {!isLive && <Foot page={page} label={page.is_call ? "Improve again" : null} />}
        </>
      )}
    </>
  );
}

/** When, how long, with whom and where. During the call, the first two are left out. */
function CallDetails({ page }: { page: NotesPage }) {
  const times = page.is_live ? [] : [page.title && page.when, page.length].filter(Boolean);
  return (
    <>
      {[...times, "with "].join(", ")}
      <Editable
        label="Name of the other person"
        text={page.them}
        isFixed={page.is_live}
        onSave={async (typed, isChanged) => isChanged && changePage("rename_other", typed)}
      />
      {page.app && ` on ${page.app}`}
    </>
  );
}

function ReadOnly({ page, progress }: { page: OtherPage; progress: string }) {
  return (
    <>
      <h1>{page.heading}</h1>
      <p className="meta">{page.is_improving && (progress || "Waiting")}</p>
      {page.text ? <div className="old">{page.text}</div> : <p>{whatIsWrong(page)}</p>}
      <Foot page={page} label={IMPROVE[page.state]} />
    </>
  );
}

const IMPROVE = {
  text: "Make new notes from the recording",
  unfinished: "Make the notes",
  damaged: null,
};

function whatIsWrong({ state, has_audio }: OtherPage) {
  if (state === "damaged") return "This page cannot be read. Its files are still there.";
  return has_audio
    ? "This recording has no notes yet."
    : "Nothing was recorded. There is no sound in this call.";
}

/** The buttons below a page. Without a label, its notes cannot be made again. */
function Foot({ page, label }: { page: NotesPage | OtherPage; label: string | null }) {
  return (
    <div className="foot">
      {label && page.has_audio && !page.is_improving && (
        <button onClick={() => void changePage("improve")}>{label}</button>
      )}
      <OtherModeButtons />
      <DeleteButton key={page.id} />
    </div>
  );
}

/** Move or copy the page to the other mode. A second click waits for the first. */
function OtherModeButtons() {
  const { name } = otherMode(useAppState().mode);
  const [isBusy, setIsBusy] = useState(false);
  const once = async (work: () => Promise<void>) => {
    setIsBusy(true);
    await work();
    setIsBusy(false);
  };
  return (
    <>
      <button disabled={isBusy} onClick={() => void once(movePage)}>
        Move to {name}
      </button>
      <button disabled={isBusy} onClick={() => void once(copyPageToOther)}>
        Copy to {name}
      </button>
    </>
  );
}

/** Asks once more before the page goes to the recycle bin. */
function DeleteButton() {
  const [isSure, setIsSure] = useState(false);
  useEffect(() => {
    if (!isSure) return;
    const timer = setTimeout(() => setIsSure(false), 4000);
    return () => clearTimeout(timer);
  }, [isSure]);
  return isSure ? (
    <button onClick={() => void deletePage()}>Move to the recycle bin?</button>
  ) : (
    <button onClick={() => setIsSure(true)}>Delete</button>
  );
}
