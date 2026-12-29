import { useEffect, useLayoutEffect, useRef, type KeyboardEvent } from "react";
import { swipe } from "../lib/motion";

const CLICK_MS = 160;

/** Text that is corrected in place. The browser changes what is inside while the user types,
 * so React only owns the element, and the text is put in by hand. */
export function Editable({
  as: Tag = "span",
  text,
  label,
  className,
  isFixed = false,
  isMarked = false,
  hasFocus = false,
  hasLines = false,
  onSave,
}: {
  as?: "span" | "h1" | "p";
  text: string;
  label: string;
  className?: string;
  isFixed?: boolean;
  isMarked?: boolean;
  /** Whether typing can begin at once. */
  hasFocus?: boolean;
  /** Whether Shift + Enter begins a new line. */
  hasLines?: boolean;
  /** Called when the user leaves the text, also if it is as before. */
  onSave: (typed: string, isChanged: boolean) => Promise<unknown>;
}) {
  const element = useRef<HTMLElement | null>(null);
  const before = useRef(text);
  const show = useRef(() => {});
  show.current = () => {
    if (element.current && document.activeElement !== element.current)
      showText(element.current, text, isMarked);
  };

  useLayoutEffect(() => show.current(), [text, isMarked]);
  useEffect(() => {
    if (hasFocus) element.current?.focus();
  }, [hasFocus]);

  const save = async () => {
    const typed = (hasLines ? element.current?.innerText : element.current?.textContent) ?? "";
    const isChanged = typed.trim() !== before.current.trim();
    // The click that ended the typing comes first, or what it hits could move away.
    if (isChanged) await new Promise((done) => setTimeout(done, CLICK_MS));
    await onSave(typed.trim(), isChanged);
    show.current(); // the text as it was, if this was refused
  };

  const onKeyDown = (event: KeyboardEvent<HTMLElement>) => {
    const isNewLine = hasLines && event.shiftKey;
    if (event.key === "Escape") event.currentTarget.textContent = before.current;
    else if (event.key !== "Enter" || isNewLine) return;
    event.preventDefault();
    event.currentTarget.blur();
  };

  return (
    <Tag
      ref={(added: HTMLElement | null) => {
        element.current = added;
      }}
      className={className}
      contentEditable={isFixed ? undefined : "plaintext-only"}
      spellCheck={false}
      aria-label={label}
      onFocus={() => {
        before.current = text;
      }}
      onBlur={() => void save()}
      onKeyDown={onKeyDown}
    />
  );
}

function showText(element: HTMLElement, text: string, isMarked: boolean) {
  if (!isMarked) {
    element.textContent = text;
    return;
  }
  const mark = document.createElement("mark");
  mark.className = "f";
  mark.textContent = text;
  element.replaceChildren(mark);
  swipe(mark);
}
