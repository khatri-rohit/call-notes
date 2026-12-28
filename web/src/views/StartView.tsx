import { useEffect, useRef } from "react";
import { useApp } from "../context/AppContext";
import { api } from "../lib/api";
import { esc, highlight } from "../lib/utils";
import { StartSentence } from "../components/StartSentence";
import type { OpenTask } from "../contract";

function TaskItem({ t }: { t: OpenTask }) {
  return (
    <li className="it" data-task={t.page} data-n={t.note}>
      <button
        type="button"
        role="checkbox"
        aria-checked="false"
        aria-label={`Done: ${t.text}`}
      />
      <div>
        <span className="tx">{esc(t.text)}</span>
        {t.deadline ? (
          <>
            {" "}
            <span className="when">{esc(t.deadline)}</span>
          </>
        ) : null}{" "}
        <span className="soft">
          {esc(t.heading)}, {esc(t.day)}
        </span>
      </div>
    </li>
  );
}

export function StartView() {
  const { state, loadStart, followCall, toast, patch } = useApp();
  const { start, call, search, tasks, pages, hits } = state;
  const findTimer = useRef<ReturnType<typeof setTimeout>>(undefined);

  useEffect(() => {
    const iv = setInterval(async () => {
      if (state.view !== "start" || state.call || document.hidden) return;
      const sel = document.querySelector("select:focus");
      if (sel) return;
      const before = JSON.stringify(state.start);
      await loadStart();
      if (
        state.view !== "start" ||
        state.call ||
        JSON.stringify(state.start) === before ||
        document.querySelector("select:focus")
      )
        return;
    }, 4000);
    return () => clearInterval(iv);
  }, [loadStart, state]);

  if (!start) {
    return (
      <p className="soft">
        Windows did not say what can be recorded. Start the app again.
      </p>
    );
  }

  const onFindInput = (value: string) => {
    patch({ search: value });
    clearTimeout(findTimer.current);
    findTimer.current = setTimeout(async () => {
      const asked = value;
      const found = await api("search", toast, asked);
      if (asked !== state.search) return;
      if (found) {
        patch({
          pages: found.pages as typeof pages,
          hits: found.hits as typeof hits,
        });
      }
    }, 200);
  };

  const hasTasks =
    tasks.mine.length > 0 || tasks.theirs.length > 0 || tasks.older > 0;

  return (
    <>
      {call ? (
        <>
          <p className="ask">A call is being recorded.</p>
          <div className="go">
            <button
              type="button"
              className="btn"
              id="to-call"
              onClick={() => void followCall()}
            >
              Back to the call
            </button>
          </div>
        </>
      ) : (
        <>
          <StartSentence prefix="Take notes on my call in" start={start} />
          <div className="go">
            <button type="button" className="btn" id="start">
              Start
            </button>
            <span className="soft">
              <span
                className={`hint${start.is_ready_problem || start.is_problem ? " problem" : ""}`}
              >
                {start.ready || start.hint}
              </span>{" "}
              Tell everyone that you are recording.
              {start.is_cloud
                ? " The words, never the sound, go to your notes model while you talk."
                : ""}
            </span>
          </div>
        </>
      )}

      <div id="owed">
        {hasTasks ? (
          <>
            {tasks.mine.length > 0 ? (
              <>
                <h2>For you</h2>
                <ul className="owed">
                  {tasks.mine.map((t) => (
                    <TaskItem key={`${t.page}-${t.note}`} t={t} />
                  ))}
                </ul>
              </>
            ) : null}
            {tasks.theirs.length > 0 ? (
              <>
                <h2>Waiting for others {tasks.theirs.length}</h2>
                <ul className="owed">
                  {tasks.theirs.map((t) => (
                    <TaskItem key={`${t.page}-${t.note}`} t={t} />
                  ))}
                </ul>
              </>
            ) : null}
            {tasks.older > 0 ? (
              <button type="button" className="quiet" id="show-older">
                Show older
              </button>
            ) : null}
          </>
        ) : null}
      </div>

      <input
        className="find"
        id="find"
        type="search"
        placeholder="Find in earlier notes"
        aria-label="Find in earlier notes"
        autoComplete="off"
        defaultValue={search}
        onInput={(e) => onFindInput(e.currentTarget.value)}
      />

      <ul className="hits">
        {search && hits.length > 0
          ? hits.map((h) => (
              <li key={`${h.page}-${h.at}`}>
                <button type="button" data-open={h.page}>
                  <span className="soft">{esc(h.day)}</span>
                  <span
                    dangerouslySetInnerHTML={{
                      __html: highlight(h.text, search),
                    }}
                  />
                </button>
              </li>
            ))
          : null}
      </ul>

      <ul className="past">
        {pages.length > 0 ? (
          pages.map((p) => (
            <li key={p.id}>
              <button type="button" data-open={p.id}>
                <span className="soft">{esc(p.day)}</span>
                <b>
                  <span>{esc(p.heading)}</span>
                </b>
                <span className="soft">{esc(p.about)}</span>
              </button>
            </li>
          ))
        ) : (
          <li className="none">
            {search ? "Nothing found." : "Your notes will appear here."}
          </li>
        )}
      </ul>
    </>
  );
}