import { useApp } from "../context/AppContext";

export function Header() {
  const { state, openStart, openSettings, fold, followCall } = useApp();
  const { view, call, page, talk } = state;
  const p = page;

  if (view === "setup") {
    return (
      <header>
        <div className="wrap">
          <b>call-notes</b>
        </div>
      </header>
    );
  }

  if (view === "settings") {
    return (
      <header>
        <div className="wrap">
          <button type="button" id="back" onClick={() => void openStart()}>
            All notes
          </button>
          <span className="push" />
        </div>
      </header>
    );
  }

  if (view === "start") {
    return (
      <header>
        <div className="wrap">
          <b>call-notes</b>
          <span className="push" />
          {call ? (
            <button type="button" id="to-call" onClick={() => void followCall()}>
              Back to the call
            </button>
          ) : (
            <>
              <button type="button" id="settings" onClick={() => void openSettings()}>
                Settings
              </button>
              <button type="button" id="blank">
                New page
              </button>
            </>
          )}
        </div>
      </header>
    );
  }

  if (!p) return <header><div className="wrap" /></header>;

  const live = !!p.is_live;
  const foldEl = p.is_call ? (
    <div className="fold push" role="group" aria-label="View">
      <button
        type="button"
        data-fold=""
        aria-pressed={!talk}
        onClick={() => fold(false)}
      >
        Notes
      </button>
      <button
        type="button"
        data-fold="1"
        aria-pressed={talk}
        onClick={() => fold(true)}
      >
        Conversation
      </button>
    </div>
  ) : (
    <span className="push" />
  );

  return (
    <header>
      <div className="wrap">
        <button type="button" id="back" onClick={() => void openStart()}>
          All notes
        </button>
        {foldEl}
        {p.can_undo && !live && p.state === "page" ? (
          <button type="button" id="undo">
            Undo
          </button>
        ) : null}
        {live || (p.state !== "page" && p.state !== "text") ? null : (
          <button type="button" id="copy">
            Copy
          </button>
        )}
      </div>
    </header>
  );
}