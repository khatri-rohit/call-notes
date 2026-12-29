import { useEffect } from "react";
import { showCall } from "./actions/call";
import { releaseSpeak } from "./actions/line";
import { loadMode, openStart } from "./actions/start";
import { CallLine } from "./components/CallLine";
import { Header } from "./components/Header";
import { RequestLine } from "./components/RequestLine";
import { receive } from "./events";
import { onKeyDown, onKeyUp } from "./keyboard";
import { ask } from "./python";
import { update, useAppState } from "./state";
import { PageView } from "./views/PageView";
import { SettingsView } from "./views/SettingsView";
import { SetupView } from "./views/SetupView";
import { StartView } from "./views/StartView";

/** Show the running call, the first start, or the start page. */
async function begin() {
  await loadMode();
  const answer = await ask("call_state");
  if (answer?.call) return showCall(answer);
  const settings = await ask("settings_page");
  if (settings?.needs_setup) return update({ view: { kind: "setup", settings, step: 0 } });
  await openStart();
}

export function App() {
  useEffect(() => {
    window.receive = receive;
    document.addEventListener("keydown", onKeyDown);
    document.addEventListener("keyup", onKeyUp);
    // The button can move away while it is held, so letting go counts everywhere.
    document.addEventListener("pointerup", releaseSpeak);
    void begin();
    return () => {
      document.removeEventListener("keydown", onKeyDown);
      document.removeEventListener("keyup", onKeyUp);
      document.removeEventListener("pointerup", releaseSpeak);
    };
  }, []);
  const { toast } = useAppState();
  return (
    <>
      <Header />
      <Main />
      <Line />
      <div id="toast" role="status">
        {toast}
      </div>
    </>
  );
}

function Main() {
  const { view } = useAppState();
  switch (view?.kind) {
    case undefined:
      return <main />;
    case "setup":
      return (
        <main>
          <SetupView key={view.step} step={view.step} settings={view.settings} />
        </main>
      );
    case "settings":
      return (
        <main>
          <SettingsView settings={view.settings} />
        </main>
      );
    case "start":
      return (
        <main>
          <StartView />
        </main>
      );
    case "page":
      return <PageView open={view} />;
  }
}

/** The line at the bottom: of the call while it runs, and else for requests. */
function Line() {
  const { view, call } = useAppState();
  if (view?.kind !== "page" || view.page.state !== "page") return <footer id="line" hidden />;
  const { page } = view;
  return (
    <footer id="line">
      {page.is_live && call ? (
        <CallLine call={call} them={page.them} />
      ) : (
        <RequestLine open={view} page={page} />
      )}
    </footer>
  );
}
