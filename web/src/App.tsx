import { useState } from "react";
import { FooterLine } from "./components/FooterLine";
import { Header } from "./components/Header";
import { Toast } from "./components/Toast";
import { AppProvider, useApp } from "./context/AppContext";
import { useGlobalHandlers } from "./hooks/useGlobalHandlers";
import { PageView } from "./views/PageView";
import { SettingsView } from "./views/SettingsView";
import { SetupView } from "./views/SetupView";
import { StartView } from "./views/StartView";

function Shell() {
  const { state, mainRef } = useApp();
  useGlobalHandlers();

  const body =
    state.view === "setup" ? (
      <SetupView />
    ) : state.view === "settings" ? (
      <SettingsView />
    ) : state.view === "start" ? (
      <StartView />
    ) : (
      <PageView />
    );

  return (
    <>
      <Header />
      <main ref={mainRef}>
        <div className="wrap" id="p">
          {body}
        </div>
      </main>
      <FooterLine />
    </>
  );
}

export default function App() {
  const [toastText, setToastText] = useState("");
  return (
    <AppProvider toastText={toastText} setToastText={setToastText}>
      <Shell />
      <Toast text={toastText} />
    </AppProvider>
  );
}