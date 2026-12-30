import { closeTab, showTab } from "../actions/page";
import { nameOf, useAppState, type OpenPage } from "../state";

/** The notes that are open. They appear once there is something to change between. */
export function Tabs() {
  const { tabs, view } = useAppState();
  const isUseful = view?.kind === "page" ? tabs.length > 1 : tabs.length > 0;
  if (!isUseful || view?.kind === "setup" || view?.kind === "settings") return null;
  return (
    <nav id="tabs" aria-label="Open notes">
      <div className="wrap">
        {tabs.map((tab) => (
          <Tab
            key={tab.page.id}
            tab={tab}
            isShown={view?.kind === "page" && view.id === tab.page.id}
          />
        ))}
      </div>
    </nav>
  );
}

function Tab({ tab, isShown }: { tab: OpenPage; isShown: boolean }) {
  const { work } = useAppState();
  const { id } = tab.page;
  const name = nameOf(tab.page);
  const running = work.find((item) => item.id === id);
  const sign = running ? (running.kind === "call" ? "rec" : "busy-dot") : tab.isNews && "news";
  const about = running ? ", working" : tab.isNews ? ", changed" : "";
  return (
    <span className="tab" data-shown={isShown || undefined}>
      <button
        aria-current={isShown ? "page" : undefined}
        aria-label={`Show ${name}${about}`}
        title={name}
        onClick={() => void showTab(id)}
        onAuxClick={(event) => event.button === 1 && void closeTab(id)}
      >
        {sign && <i className={sign} />}
        <span>{name}</span>
      </button>
      <button className="close" aria-label={`Close ${name}`} onClick={() => void closeTab(id)}>
        ×
      </button>
    </span>
  );
}
