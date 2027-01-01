import { moveRow, pinRow, placeFor, stepRow, type Row } from "../actions/home";
import type { HomeList } from "../contract";
import { startDrag } from "../lib/drag";
import { Handle } from "./Handle";
import { Pin } from "./Pin";

/** The pin and the dots of a row in a list of the home page. */
export const RowTools = ({
  list,
  rows,
  row,
  label,
}: {
  list: HomeList;
  /** The whole list as it is shown, which says where this row may go. */
  rows: Row[];
  row: Row;
  label: string;
}) => (
  <div className="tools">
    <Pin label={label} isPinned={row.is_pinned} onPress={() => void pinRow(list, row)} />
    <Handle
      label={label}
      onStep={(step) => void stepRow(list, rows, row.key, step)}
      onDrag={(event) =>
        startDrag(event, {
          source: event.currentTarget.closest<HTMLElement>("[data-key]"),
          items: `[data-list="${list}"] > [data-key]`,
          label,
          canDrop: (drop) => placeFor(rows, row.key, drop) !== null,
          onDrop: (drop) => void moveRow(list, rows, row.key, placeFor(rows, row.key, drop)),
        })
      }
    />
  </div>
);
