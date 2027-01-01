import { useEffect, useRef, useState, type CSSProperties } from "react";
import { moveBlock, stepBlock } from "../actions/move";
import { copyText, changePage, sayRemoved } from "../actions/page";
import { openPageById } from "../actions/start";
import { Editable } from "../components/Editable";
import { Handle } from "../components/Handle";
import { Updating } from "../components/Updating";
import type { ChartBlock, NotesPage, TableBlock, TextBlock } from "../contract";
import { startDrag } from "../lib/drag";
import { amount, calm } from "../lib/utils";
import type { Block, OpenPage, Selection } from "../state";
import { Curve, Diagram } from "./Drawing";

const ARRIVAL_MS = 1700;

/** What the style sheet uses to let the parts of a block appear one after another. */
const place = (index: number): CSSProperties & { "--i": number } => ({ "--i": index });

export function BlockView({
  page,
  block,
  isLocked,
  chosen,
  changed,
}: {
  page: NotesPage;
  block: Block;
  /** Whether a request is changing it now. */
  isLocked: boolean;
  chosen: Selection | null;
  changed: OpenPage["changed"];
}) {
  const box = useRef<HTMLDivElement>(null);
  const [isArriving, setIsArriving] = useState(changed !== null && changed.old === null);

  useEffect(() => {
    if (!isArriving) return;
    box.current?.scrollIntoView({
      block: "center",
      behavior: calm() ? "instant" : "smooth",
    });
    const timer = setTimeout(() => setIsArriving(false), ARRIVAL_MS);
    return () => clearTimeout(timer);
  }, [isArriving]);

  const classes = ["blk", chosen && "sel", isArriving && "in", isLocked && "locked"];
  return (
    <div
      ref={box}
      className={classes.filter(Boolean).join(" ")}
      data-b={block.id}
      aria-busy={isLocked}
      inert={isLocked}
      tabIndex={0}
      aria-label={block.title || "Text"}
      onKeyDown={(event) => {
        if (event.key === "Enter" && event.target === event.currentTarget)
          event.currentTarget.click();
      }}
    >
      {isLocked && <Updating />}
      {!page.is_live && !isLocked && (
        <Handle
          label={block.title || "this text"}
          onStep={(step) => void stepBlock(page, block.id, step)}
          onDrag={(event) =>
            startDrag(event, {
              source: box.current,
              items: ".blk",
              label: block.title || "Text",
              onDrop: ({ element, side }) => {
                const at = page.blocks.findIndex(({ id }) => id === element.dataset.b);
                const before = page.blocks[side === "after" ? at + 1 : at];
                void moveBlock(page, block.id, before?.id ?? null);
              },
            })
          }
        />
      )}
      {block.title && <h3>{block.title}</h3>}
      <Inside block={block} old={changed?.old ?? null} chosenNode={chosen?.node ?? null} />
    </div>
  );
}

function Inside({
  block,
  old,
  chosenNode,
}: {
  block: Block;
  old: Block | null;
  chosenNode: string | null;
}) {
  switch (block.kind) {
    case "text":
      return <Text block={block} isChanged={old !== null} />;
    case "table":
      return <Table block={block} old={old?.kind === "table" ? old : null} />;
    case "diagram":
      return (
        <Diagram
          block={block}
          old={old?.kind === "diagram" ? old : null}
          chosenNode={chosenNode}
        />
      );
    case "chart":
      return block.is_line ? <Curve block={block} /> : <Bars block={block} />;
  }
}

const Text = ({ block, isChanged }: { block: TextBlock; isChanged: boolean }) => (
  <>
    <Editable
      as="p"
      className={isChanged ? "new" : ""}
      label="Text"
      text={block.text}
      hasLines
      onSave={async (typed, isTyped) => {
        if (!isTyped) return;
        if (typed) await changePage("write_text", block.id, typed);
        else if (await changePage("remove_block", block.id)) sayRemoved();
      }}
    />
    {block.is_message && (
      <button className="quiet" onClick={() => void copyText(block.text)}>
        Copy message
      </button>
    )}
  </>
);

/** An answer from several notes names each one this way, so that it can be opened. */
const PAGE_NAME = /^\d{4}-\d\d-\d\d_\d{6}(-[\w-]+)?$/;

/** A table, in which the cells that differ from the old one are marked. */
function Table({ block, old }: { block: TableBlock; old: TableBlock | null }) {
  const markOf = (cell: string, before: string | undefined) =>
    old && cell !== before ? "new" : "";
  return (
    <div className="wide">
      <table>
        <thead>
          <tr style={place(0)}>
            {block.columns.map((name, column) => (
              <th key={column} className={markOf(name, old?.columns[column])}>
                {name}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {block.rows.map((cells, row) => (
            <tr key={row} style={place(row + 1)}>
              {cells.map((cell, column) => (
                <td key={column} className={markOf(cell, old?.rows[row]?.[column])}>
                  {PAGE_NAME.test(cell) ? (
                    <button className="quiet" onClick={() => void openPageById(cell)}>
                      Open
                    </button>
                  ) : (
                    cell
                  )}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

const LONGEST_BAR = 80; // percent, which leaves room for the number

function Bars({ block }: { block: ChartBlock }) {
  const highest = Math.max(...block.points.map(({ value }) => Math.abs(value))) || 1;
  const hasUnit = block.unit && block.unit.toLowerCase() !== block.title.toLowerCase();
  return (
    <>
      {hasUnit && (
        <p className="soft" style={{ fontSize: 16 }}>
          {block.unit}
        </p>
      )}
      {block.points.map(({ label, value, is_marked }, index) => (
        <div key={index} className={is_marked ? "bar new" : "bar"} style={place(index)}>
          <span>{label}</span>
          <div>
            <i style={{ width: `${(Math.abs(value) / highest) * LONGEST_BAR}%` }} />
            <b>{amount(value)}</b>
          </div>
        </div>
      ))}
    </>
  );
}
