import {
  useCallback,
  useEffect,
  useLayoutEffect,
  useRef,
  useState,
  type PointerEvent,
} from "react";
import { canAsk, choosePart, selectLine } from "../actions/line";
import { changePage } from "../actions/page";
import type { ChartBlock, DiagramBlock, Node } from "../contract";
import { drawCurve } from "../lib/curve";
import { drawDiagram } from "../lib/diagram";

const SMALLEST_MOVE = 5; // pixels. Less is a click by an unsteady hand

/** The width of the window, since a drawing has to fit into it. */
function useWindowWidth() {
  const [width, setWidth] = useState(innerWidth);
  useEffect(() => {
    const onResize = () => setWidth(innerWidth);
    window.addEventListener("resize", onResize);
    return () => window.removeEventListener("resize", onResize);
  }, []);
  return width;
}

/** A line chart. */
export function Curve({ block }: { block: ChartBlock }) {
  const box = useRef<HTMLDivElement>(null);
  const width = useWindowWidth();
  useLayoutEffect(() => {
    if (box.current) box.current.innerHTML = drawCurve(block, box.current.clientWidth);
  }, [block, width]);
  return <div className="wide" ref={box} />;
}

/** A diagram whose boxes can be chosen with a click, and dragged to another place. */
export function Diagram({
  block,
  old,
  chosenNode,
}: {
  block: DiagramBlock;
  old: DiagramBlock | null;
  chosenNode: string | null;
}) {
  const box = useRef<HTMLDivElement>(null);
  const width = useWindowWidth();

  const draw = useCallback(
    (nodes: Node[]) => {
      if (box.current)
        box.current.innerHTML = drawDiagram({ ...block, nodes }, old, box.current.clientWidth);
    },
    [block, old],
  );
  useLayoutEffect(() => draw(block.nodes), [block, draw, width]);

  /* Only a class changes when a box is chosen. Drawing again would remove the box between
     the press and the click, and the click would then choose the whole diagram. */
  useLayoutEffect(() => {
    box.current
      ?.querySelectorAll<SVGGElement>(".node")
      .forEach((shape) => shape.classList.toggle("on", shape.dataset.node === chosenNode));
  });

  const onPointerDown = ({ target, clientX, clientY }: PointerEvent) => {
    const id = target instanceof Element && target.closest<SVGGElement>(".node")?.dataset.node;
    const node = block.nodes.find((candidate) => candidate.id === id);
    if (!node || !canAsk()) return;
    let moved: Node | null = null;

    // On the document, because a fast pointer leaves the box that it drags.
    const drag = new AbortController();
    const onDocument = { signal: drag.signal };
    document.addEventListener(
      "pointermove",
      (event) => {
        const [right, down] = [event.clientX - clientX, event.clientY - clientY];
        if (!moved && Math.hypot(right, down) < SMALLEST_MOVE) return;
        const place = { moved_x: node.moved_x + right, moved_y: node.moved_y + down };
        const dragged = { ...node, ...place };
        moved = dragged;
        draw(block.nodes.map((other) => (other === node ? dragged : other)));
      },
      onDocument,
    );
    document.addEventListener(
      "pointerup",
      async () => {
        drag.abort();
        if (!moved) {
          choosePart(block.id, node.id);
          setTimeout(selectLine);
          return;
        }
        const { moved_x, moved_y } = moved;
        if (!(await changePage("move_node", block.id, node.id, moved_x, moved_y)))
          draw(block.nodes);
      },
      onDocument,
    );
    document.addEventListener(
      "pointercancel",
      () => {
        drag.abort();
        draw(block.nodes);
      },
      onDocument,
    );
  };

  return <div className="wide" ref={box} onPointerDown={onPointerDown} />;
}
