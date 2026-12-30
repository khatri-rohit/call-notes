import { useRef, type KeyboardEvent, type PointerEvent, type ReactNode } from "react";
import { composer, scopeNow } from "../actions/line";
import { moveNotch } from "../actions/start";
import type { Place, RunningWork } from "../contract";
import { amount } from "../lib/utils";
import { openNotes, update, useAppState } from "../state";
import { CallLine, CallPanel } from "./CallLine";
import { NotchPanel } from "./NotchPanel";
import { RequestLine } from "./RequestLine";

const ROWS = ["top", "bottom"] as const;
const COLUMNS = ["-left", "", "-right"] as const;
const SMALLEST_MOVE = 5;

const placeAt = (row: number, column: number) => `${ROWS[row]}${COLUMNS[column]}` as Place;

/** The next place in the direction of an arrow key, or the same one at the edge. */
function placeBeside(place: Place, key: string): Place {
  const row = place.startsWith("top") ? 0 : 1;
  const column = place.endsWith("left") ? 0 : place.endsWith("right") ? 2 : 1;
  if (key === "ArrowUp") return placeAt(0, column);
  if (key === "ArrowDown") return placeAt(1, column);
  if (key === "ArrowLeft") return placeAt(row, Math.max(column - 1, 0));
  if (key === "ArrowRight") return placeAt(row, Math.min(column + 1, 2));
  return place;
}

/** The line that floats above the page: a running call, or requests to one or more notes. It
 * can be put in six places, and text is never hidden behind it when the page is scrolled. */
export function Notch() {
  const { call, place, isNotchOpen, work } = useAppState();
  const box = useRef<HTMLElement>(null);
  const page = openNotes();
  const isLive = !!page?.is_live && !!call;
  const now = composer();
  if (!isLive && !now) return <footer id="line" hidden />;

  const move = ({ button, clientX, clientY }: PointerEvent) => {
    const element = box.current;
    if (button || !element) return;
    const drag = new AbortController();
    const onDocument = { signal: drag.signal };
    let isMoved = false;
    const letGo = () => {
      drag.abort();
      element.style.translate = "";
      delete element.dataset.held;
    };
    document.addEventListener(
      "pointermove",
      (event) => {
        const [right, down] = [event.clientX - clientX, event.clientY - clientY];
        if (!isMoved && Math.hypot(right, down) < SMALLEST_MOVE) return;
        isMoved = true;
        element.dataset.held = "";
        element.style.translate = `${right}px ${down}px`;
      },
      onDocument,
    );
    document.addEventListener(
      "pointerup",
      (event) => {
        letGo();
        if (!isMoved) return;
        const column = Math.min(Math.floor((event.clientX / innerWidth) * 3), 2);
        void moveNotch(placeAt(event.clientY < innerHeight / 2 ? 0 : 1, Math.max(column, 0)));
      },
      onDocument,
    );
    document.addEventListener("pointercancel", letGo, onDocument);
  };

  const onKeyDown = (event: KeyboardEvent) => {
    const next = placeBeside(place, event.key);
    if (!event.key.startsWith("Arrow")) return;
    event.preventDefault();
    event.stopPropagation();
    void moveNotch(next);
  };

  return (
    <footer id="line" ref={box} data-place={place}>
      {isLive && call.isPanelOpen && <CallPanel trouble={call.trouble} />}
      {isNotchOpen && !(isLive && call.isPanelOpen) && <NotchPanel canChoose={!isLive} />}
      <div className="pill">
        <button
          type="button"
          className="grip"
          aria-label="Move this bar"
          title="Drag it to another place, or press an arrow key. Double-click puts it back"
          onPointerDown={move}
          onDoubleClick={() => void moveNotch("bottom")}
          onKeyDown={onKeyDown}
        >
          <i />
        </button>
        {isLive ? <CallLine call={call} them={page.them} /> : <RequestLine now={now!} />}
        <PanelButton isLive={isLive} work={work} />
      </div>
    </footer>
  );
}

/** Says what the line is about and how much runs, and opens the panel for both. */
function PanelButton({ isLive, work }: { isLive: boolean; work: RunningWork[] }): ReactNode {
  const { isNotchOpen, many } = useAppState();
  const running = work.filter(({ kind }) => !isLive || kind !== "call").length;
  if (isLive && !running) return null;
  const scope = scopeNow();
  const about = {
    note: "This note",
    several: `${amount(many.chosen.length)} ${many.chosen.length === 1 ? "note" : "notes"}`,
    all: "All notes",
  }[scope];
  return (
    <button
      id="about"
      aria-expanded={isNotchOpen}
      title="Choose notes, and see what is running"
      onClick={() => update({ isNotchOpen: !isNotchOpen })}
    >
      {!isLive && <span>{about}</span>}{" "}
      {running > 0 && (
        <span className="running">
          <i className="busy-dot" />
          {running} running
        </span>
      )}
    </button>
  );
}
