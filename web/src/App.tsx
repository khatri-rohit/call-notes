import { useEffect } from "react";
import { showCall } from "./actions/call";
import { releaseSpeak } from "./actions/line";
import { loadMode, loadNotch, openStart } from "./actions/start";
import { undoAtHome } from "./actions/home";
import { undoFromToast } from "./actions/page";
import { Header } from "./components/Header";
import { Notch } from "./components/Notch";
import { Tabs } from "./components/Tabs";
import { receive } from "./events";
import { onKeyDown, onKeyUp } from "./keyboard";
import { ask } from "./python";
import { openPage, update, useAppState, type Toast } from "./state";
import { PageView } from "./views/PageView";
import { SettingsView } from "./views/SettingsView";
import { SetupView } from "./views/SetupView";
import { StartView } from "./views/StartView";

/** Show the running call, the first start, or the start page. */
async function begin() {
  await Promise.all([loadMode(), loadNotch()]);
  const answer = await ask("call_state");
  if (answer?.call) return showCall(answer);
  const settings = await ask("settings_page");
  if (settings?.needs_setup) return update({ view: { kind: "setup", settings, step: 0 } });
  await openStart();
}

/** Take back the change that the message is about. */
const undoLast = (undo: Toast["undo"]) =>
  undo === "home" ? undoAtHome() : undo && undoFromToast(undo.page);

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
  const { toast, place } = useAppState();
  return (
    <>
      <Header />
      <Tabs />
      <Main />
      <Notch />
      <div id="toast" role="status" data-place={place}>
        {toast.text}
        {toast.undo && <button onClick={() => void undoLast(toast.undo)}>Undo</button>}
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
    case "page": {
      const open = openPage();
      return open ? <PageView open={open} /> : <main />;
    }
  }
}
