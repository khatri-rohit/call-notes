import type { PageId } from "./contract";
import { current, update } from "./state";

let timer: ReturnType<typeof setTimeout>;

/** Show a short message, which goes away by itself. */
export function notify(text: string, milliseconds = 2800, undo: PageId | null = null) {
  update({ toast: { text, undo } });
  clearTimeout(timer);
  timer = setTimeout(hideToast, milliseconds);
}

export const hideToast = () => update({ toast: { text: "", undo: null } });

/** Add a message to one that may still be shown, such as why a call ended. */
export const notifyAlso = (text: string) =>
  notify(`${current().toast.text} ${text}`.trim(), 9000);
