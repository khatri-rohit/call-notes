import type { ReactNode } from "react";
import { followCall } from "../actions/call";
import { changePage, copyPage, goBack, showConversation } from "../actions/page";
import { openSettings } from "../actions/settings";
import { makePage, openStart, switchMode } from "../actions/start";
import type { Mode } from "../contract";
import { openPage, useAppState, type OpenPage } from "../state";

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
      return (
        <>
          <Back />
          <AllNotes />
        </>
      );
    case "start":
      return (
        <>
          <Back />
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
    case "page": {
      const open = openPage();
      return open && <PageButtons open={open} />;
    }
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

const AllNotes = () => <button onClick={() => void openStart()}>All notes</button>;

/** To where the user was before, if there is such a place. */
const Back = () =>
  useAppState().trail.length > 0 && (
    <button className="back" title="Alt + Left" onClick={() => void goBack()}>
      <svg viewBox="0 0 10 16" width="10" height="16" aria-hidden="true">
        <path d="M8.5 1.5 2 8l6.5 6.5" />
      </svg>
      Back
    </button>
  );

function PageButtons({ open: { page, isConversation } }: { open: OpenPage }) {
  const isNotes = page.state === "page";
  const isLive = isNotes && page.is_live;
  return (
    <>
      <Back />
      <AllNotes />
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
        <button title="Ctrl + Z" onClick={() => void changePage("undo")}>
          Undo
        </button>
      )}
      {isNotes && page.can_redo && !isLive && (
        <button title="Ctrl + Y" onClick={() => void changePage("redo")}>
          Redo
        </button>
      )}
      {(page.state === "text" || (isNotes && !isLive)) && (
        <button onClick={() => void copyPage()}>Copy</button>
      )}
    </>
  );
}
