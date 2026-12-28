import { useEffect, useRef, type CSSProperties } from "react";
import { useApp } from "../../context/AppContext";
import { drawCurve, drawDiagram } from "../../lib/diagram";
import { amount, esc } from "../../lib/utils";
import type { BlockJson } from "../../vite-env.d";

function cellMark(
  row: string[],
  x: number,
  y: number,
  old: BlockJson | null | undefined,
) {
  if (!old || old.kind !== "table") return "";
  const cols = old.columns as string[] | undefined;
  const rows = old.rows as string[][] | undefined;
  if (x >= (cols?.length ?? 0)) return "new";
  const oldRow = y < 0 ? cols : rows?.[y];
  if (oldRow && oldRow[x] !== row[x]) return "new";
  return "";
}

function inner(b: BlockJson, changed: { id: string; old: BlockJson | null } | null) {
  const old = changed?.id === b.id ? changed.old : null;
  const title = b.title ? <h3>{esc(b.title)}</h3> : null;
  if (b.kind === "text") {
    return (
      <>
        {title}
        <p
          className={old ? "new" : ""}
          contentEditable="plaintext-only"
          suppressContentEditableWarning
          spellCheck={false}
          data-edit="text"
        >
          {esc(b.text ?? "")}
        </p>
        {b.is_message ? (
          <button type="button" className="quiet" data-copy>
            Copy message
          </button>
        ) : null}
      </>
    );
  }
  if (b.kind === "table") {
    const columns = b.columns ?? [];
    const rows = b.rows ?? [];
    return (
      <>
        {title}
        <div className="wide">
          <table>
            <thead>
              <tr style={{ "--i": 0 } as CSSProperties}>
                {columns.map((c, x) => (
                  <th key={x} className={cellMark(columns, x, -1, old)}>
                    {esc(c)}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {rows.map((r, y) => (
                <tr key={y} style={{ "--i": y + 1 } as CSSProperties}>
                  {r.map((c, x) => (
                    <td key={x} className={cellMark(r, x, y, old)}>
                      {esc(c)}
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </>
    );
  }
  if (b.kind === "chart") {
    const unit =
      b.unit && b.unit.toLowerCase() !== (b.title ?? "").toLowerCase() ? (
        <p className="soft" style={{ fontSize: 16 }}>
          {esc(b.unit)}
        </p>
      ) : null;
    if (b.is_line) {
      return (
        <>
          {title}
          {unit}
          <div className="wide" />
        </>
      );
    }
    const points = b.points ?? [];
    const top = Math.max(...points.map((p) => Math.abs(p.value)), 0) || 1;
    return (
      <>
        {title}
        {unit}
        {points.map((p, i) => (
          <div
            key={i}
            className={`bar ${p.is_marked ? "new" : ""}`}
            style={{ "--i": i } as CSSProperties}
          >
            <span>{esc(p.label)}</span>
            <div>
              <i style={{ width: `${(Math.abs(p.value) / top) * 80}%` }} />
              <b>{esc(amount(p.value))}</b>
            </div>
          </div>
        ))}
      </>
    );
  }
  return (
    <>
      {title}
      <div className="wide" />
    </>
  );
}

export function BlockShell({ b }: { b: BlockJson }) {
  const { state } = useApp();
  const wideRef = useRef<HTMLDivElement>(null);
  const sel = state.sel === b.id;

  useEffect(() => {
    const el = wideRef.current;
    if (!el) return;
    if (b.kind === "diagram") {
      const old =
        state.changed?.id === b.id && state.changed.old?.kind === "diagram"
          ? state.changed.old
          : null;
      const isNew = (n: { id: string; label: string }) =>
        old && !(old.nodes ?? []).some((o) => o.id === n.id && o.label === n.label);
      const fresh = new Set(
        (b.nodes ?? []).filter(isNew).map((n) => n.id),
      );
      drawDiagram(b, el, fresh, sel ? state.node : null);
    } else if (b.kind === "chart" && b.is_line) {
      drawCurve(b, el);
    }
  }, [b, sel, state.node, state.changed]);

  const wide =
    b.kind === "diagram" || (b.kind === "chart" && b.is_line) ? (
      <div className="wide" ref={wideRef} />
    ) : null;

  const content = inner(b, state.changed);
  if (wide) {
    return (
      <div
        className={`blk ${sel ? "sel" : ""}`}
        data-b={b.id}
        tabIndex={0}
        aria-label={b.title || "Text"}
      >
        {b.kind === "diagram" || b.is_line ? (
          <>
            {b.title ? <h3>{esc(b.title)}</h3> : null}
            {wide}
          </>
        ) : (
          content
        )}
      </div>
    );
  }

  return (
    <div
      className={`blk ${sel ? "sel" : ""}`}
      data-b={b.id}
      tabIndex={0}
      aria-label={b.title || "Text"}
    >
      {content}
    </div>
  );
}