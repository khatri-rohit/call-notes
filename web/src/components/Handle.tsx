import type { PointerEvent } from "react";

/** Six dots to drag something by. With the arrow keys it moves one place at a time. */
export const Handle = ({
  label,
  onDrag,
  onStep,
}: {
  label: string;
  onDrag: (event: PointerEvent<HTMLElement>) => void;
  onStep: (step: 1 | -1) => void;
}) => (
  <button
    type="button"
    className="handle"
    aria-label={`Move ${label}`}
    title="Drag to move, or press an arrow key"
    onPointerDown={onDrag}
    onClick={(event) => event.stopPropagation()}
    onKeyDown={(event) => {
      if (event.key !== "ArrowUp" && event.key !== "ArrowDown") return;
      event.preventDefault();
      event.stopPropagation(); // the arrows would also go to the next note
      onStep(event.key === "ArrowUp" ? -1 : 1);
    }}
  >
    <svg viewBox="0 0 10 16" width="10" height="16" aria-hidden="true">
      {[2, 8, 14].flatMap((y) =>
        [2, 8].map((x) => <circle key={`${x} ${y}`} cx={x} cy={y} r="1.5" />),
      )}
    </svg>
  </button>
);
