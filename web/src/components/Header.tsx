import type { ReactNode } from "react";
import { followCall } from "../actions/call";
import { changePage, copyPage, showConversation } from "../actions/page";
import { openSettings } from "../actions/settings";
import { makePage, openStart, switchMode } from "../actions/start";
import type { Mode } from "../contract";
import { useAppState, type OpenPage } from "../state";

export function Header() {
  return (
    <header>
      <div className="wrap">
        <Buttons />
      </div>
    </header>
  );
}

function Buttons(): ReactNode {
  const { view, call } = useAppState();
  switch (view?.kind) {
    case undefined:
    case "setup":
      return <b>call-notes</b>;
    case "settings":
      return <Back />;
    case "start":
      return (
        <>
          <b>call-notes</b>
          {!call && <Modes />}
          <span className="push" />
          {call ? (
            <button onClick={() => void followCall()}>Back to the call</button>
          ) : (
            <>
              <button onClick={() => void openSettings()}>Settings</button>
              <button onClick={() => void makePage()}>New page</button>
            </>
          )}
        </>
      );
    case "page":
      return <PageButtons open={view} />;
  }
}

const MODES: { mode: Mode; name: string }[] = [
  { mode: "work", name: "Work" },
  { mode: "personal", name: "Personal" },
];

/** Work and personal pages are never shown together. */
function Modes() {
  const { mode: shown } = useAppState();
  return (
    <div className="fold" role="group" aria-label="Mode">
      {MODES.map(({ mode, name }) => (
        <button key={mode} aria-pressed={mode === shown} onClick={() => void switchMode(mode)}>
          {name}
        </button>
      ))}
    </div>
  );
}

const Back = () => <button onClick={() => void openStart()}>All notes</button>;

function PageButtons({ open: { page, isConversation } }: { open: OpenPage }) {
  const isNotes = page.state === "page";
  const isLive = isNotes && page.is_live;
  return (
    <>
      <Back />
      {isNotes && page.mode === "personal" && <span className="soft">Personal</span>}
      {isNotes && page.is_call ? (
        <div className="fold push" role="group" aria-label="View">
          <button aria-pressed={!isConversation} onClick={() => showConversation(false)}>
            Notes
          </button>
          <button aria-pressed={isConversation} onClick={() => showConversation(true)}>
            Conversation
          </button>
        </div>
      ) : (
        <span className="push" />
      )}
      {isNotes && page.can_undo && !isLive && (
        <button onClick={() => void changePage("undo")}>Undo</button>
      )}
      {(page.state === "text" || (isNotes && !isLive)) && (
        <button onClick={() => void copyPage()}>Copy</button>
      )}
    </>
  );
}
