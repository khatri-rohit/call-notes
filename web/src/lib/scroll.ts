import { flushSync } from "react-dom";
import { openPage } from "../state";
import { calm } from "./utils";

const NEAR_END = 160; // pixels

export const mainElement = () => document.querySelector("main");

export function scrollToStart(isLive = false) {
  const main = mainElement();
  if (main) main.scrollTop = isLive ? main.scrollHeight : 0;
}

/** Draw a change of the conversation. Whoever reads its end keeps seeing the end. */
export function keepAtEnd(change: () => void) {
  const main = mainElement();
  const id = openPage()?.page.id;
  const wasAtEnd = main && main.scrollHeight - main.scrollTop - main.clientHeight < NEAR_END;
  flushSync(change);
  if (wasAtEnd && openPage()?.page.id === id && openPage()?.isConversation)
    main.scrollTo({ top: main.scrollHeight, behavior: calm() ? "instant" : "smooth" });
}
