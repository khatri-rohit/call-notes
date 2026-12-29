import { useApp } from "../context/AppContext";
import { CallConversation, CallNotes } from "./call/CallNotes";
import { BlockShell } from "./page/BlockShell";

export function PageView() {
  const { state, isLive } = useApp();
  const p = state.page;
  if (!p) return null;

  if (p.state !== "page") {
    const about =
      p.state === "unfinished"
        ? p.has_audio
          ? "This recording has no notes yet."
          : "Nothing was recorded. There is no sound in this call."
        : p.state === "damaged"
          ? "This page cannot be read. Its files are still there."
          : "";
    return (
      <>
        <h1>{p.heading}</h1>
        <p className="meta state">
          {p.is_improving ? p.progress || "Waiting" : ""}
        </p>
        {p.text ? (
          <div className="old">{p.text}</div>
        ) : (
          <p>{about}</p>
        )}
        <PageFoot />
      </>
    );
  }

  const live = isLive();
  const title = p.title || (p.is_call ? p.heading : "Untitled");
  const meta = p.is_call ? (
    <>
      {!live && p.title ? p.when : null}
      {!live && p.length ? (
        <>
          {p.title ? ", " : ""}
          {p.length},{" "}
        </>
      ) : !live && p.title ? (
        ", "
      ) : null}
      with{" "}
      <span
        contentEditable={live ? undefined : "plaintext-only"}
        suppressContentEditableWarning
        data-edit="them"
        aria-label="Name of the other person"
      >
        {p.them}
      </span>
      {p.app ? <> on {p.app}</> : null}
    </>
  ) : (
    p.when ?? ""
  );

  const changed =
    !live && state.pass ? (
      <p className="soft pass">
        {state.pass}{" "}
        <button type="button" className="quiet" id="show-pass">
          Show
        </button>
      </p>
    ) : null;

  return (
    <>
      <h1
        contentEditable={live ? undefined : "plaintext-only"}
        suppressContentEditableWarning
        data-edit="title"
        aria-label="Title"
      >
        {live ? "Your call" : title}
      </h1>
      <p className="meta">{meta}</p>
      {changed}
      {p.is_call ? (
        <div id="body">{state.talk ? <CallConversation /> : <CallNotes />}</div>
      ) : null}
      <div id="blocks">
        {state.talk ? null : p.blocks.map((b) => <BlockShell key={b.id} b={b} />)}
      </div>
      {live || state.talk ? null : <PageFoot />}
    </>
  );
}

function PageFoot() {
  const { state } = useApp();
  const p = state.page;
  if (!p) return null;
  const label =
    p.state === "page"
      ? "Improve again"
      : p.state === "text"
        ? "Make new notes from the recording"
        : "Make the notes";
  const canImprove =
    p.has_audio &&
    !p.is_improving &&
    (p.is_call || p.state !== "page") &&
    p.state !== "damaged";
  return (
    <div className="foot">
      {canImprove ? (
        <button type="button" id="improve">
          {label}
        </button>
      ) : null}
      <button type="button" id="delete">
        Delete
      </button>
    </div>
  );
}