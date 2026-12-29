import { current, update } from "./state";

let timer: ReturnType<typeof setTimeout>;

/** Show a short message, which goes away by itself. */
export function notify(text: string, milliseconds = 2800) {
  update({ toast: text });
  clearTimeout(timer);
  timer = setTimeout(() => update({ toast: "" }), milliseconds);
}

/** Add a message to one that may still be shown, such as why a call ended. */
export const notifyAlso = (text: string) => notify(`${current().toast} ${text}`.trim(), 9000);
