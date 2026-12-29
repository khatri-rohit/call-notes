import { useEffect } from "react";
import { followCall, startCall } from "../actions/call";
import { loadStart, loadTasks, openPageById, search, tickTask } from "../actions/start";
import { Marked } from "../components/Marked";
import { StartSentence } from "../components/StartSentence";
import type { ListedTask, StartPage } from "../contract";
import { markWords } from "../lib/utils";
import { useAppState } from "../state";

const LOOK_AGAIN_MS = 4000;

export function StartView() {
  const { start, call } = useAppState();
  return (
    <div className="wrap">
      {call && <RunningCall />}
      {!call && start && <StartCall start={start} />}
      {!call && !start && (
        <p className="soft">Windows did not say what can be recorded. Start the app again.</p>
      )}
      <Tasks />
      <Search />
    </div>
  );
}

const RunningCall = () => (
  <>
    <p className="ask">A call is being recorded.</p>
    <div className="go">
      <button className="btn" onClick={() => void followCall()}>
        Back to the call
      </button>
    </div>
  </>
);

function StartCall({ start }: { start: StartPage }) {
  const { isStarting } = useAppState();

  // Apps open and headsets are plugged in while this page waits.
  useEffect(() => {
    const timer = setInterval(() => {
      if (!document.hidden && !document.querySelector("select:focus")) void loadStart();
    }, LOOK_AGAIN_MS);
    return () => clearInterval(timer);
  }, []);

  return (
    <>
      <StartSentence prefix="Take notes on my call in" start={start} />
      <div className="go">
        <button className="btn" disabled={isStarting} onClick={() => void startCall()}>
          {isStarting ? "Starting" : "Start"}
        </button>
        <span className="soft">
          <span className={start.is_problem ? "hint problem" : "hint"}>{start.ready}</span> Tell
          everyone that you are recording.
          {start.is_cloud &&
            " The words, never the sound, go to your notes model while you talk."}
        </span>
      </div>
    </>
  );
}

function Tasks() {
  const { mine, theirs, older } = useAppState().tasks;
  return (
    <div id="owed">
      <TaskList title="For you" tasks={mine} />
      <TaskList title={`Waiting for others ${theirs.length}`} tasks={theirs} />
      {older > 0 && (
        <button className="quiet" onClick={() => void loadTasks(true)}>
          Show older
        </button>
      )}
    </div>
  );
}

function TaskList({ title, tasks }: { title: string; tasks: ListedTask[] }) {
  if (!tasks.length) return null;
  return (
    <>
      <h2>{title}</h2>
      <ul className="owed">
        {tasks.map((task) => (
          <li className="it" key={`${task.page} ${task.note}`}>
            <button
              role="checkbox"
              aria-checked="false"
              aria-label={`Done: ${task.text}`}
              onClick={() => void tickTask(task)}
            />
            <div>
              <span className="tx">{task.text}</span>{" "}
              {task.deadline && <span className="when">{task.deadline} </span>}
              <span className="soft">
                {task.heading}, {task.day}
              </span>
            </div>
          </li>
        ))}
      </ul>
    </>
  );
}

function Search() {
  const { search: words, hits, pages } = useAppState();
  return (
    <>
      <input
        className="find"
        id="find"
        type="search"
        placeholder="Find in earlier notes"
        aria-label="Find in earlier notes"
        autoComplete="off"
        value={words}
        onChange={(event) => search(event.currentTarget.value)}
      />
      <ul className="hits">
        {words &&
          hits.map((hit, index) => (
            <li key={index}>
              <button onClick={() => void openPageById(hit.page)}>
                <span className="soft">{hit.day}</span>
                <span>
                  <Marked parts={markWords(hit.text, words)} />
                </span>
              </button>
            </li>
          ))}
      </ul>
      <ul className="past">
        {pages.map((page) => (
          <li key={page.id}>
            <button onClick={() => void openPageById(page.id)}>
              <span className="soft">{page.day}</span>
              <b>
                <span>{page.heading}</span>
              </b>
              <span className="soft">{page.about}</span>
            </button>
          </li>
        ))}
        {!pages.length && (
          <li className="none">{words ? "Nothing found." : "Your notes will appear here."}</li>
        )}
      </ul>
    </>
  );
}
