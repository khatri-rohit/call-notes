import type { Answers } from "../contract";
import { ask } from "../python";
import { current, findTab, openNotes, update, updateCall } from "../state";
import { notify } from "../toast";
import { putTab } from "./go";
import { refreshPage, showNewNotes, showPage } from "./page";
import { loadStart, openPageById, openStart } from "./start";

/** Python announces every start and end by itself, and followCall() then shows it. */
export async function startCall() {
  if (current().isStarting) return;
  update({ isStarting: true });
  await ask("start_call");
  update({ isStarting: false });
}

export async function endCall() {
  if (current().call?.isEnding) return;
  updateCall({ isEnding: true });
  await ask("end_call");
  updateCall({ isEnding: false });
}

/** Show the running call, or the page of the one that just ended. */
export async function followCall(problem = "") {
  if (problem) notify(problem, 9000);
  const answer = await ask("call_state");
  if (!answer) return;
  if (answer.call) return showCall(answer);
  const { call, view } = current();
  const wasOpen = openNotes()?.is_live;
  update({ call: null });
  if (call && wasOpen) await openPageById(call.id);
  else if (call && findTab(call.id)) {
    const ended = await ask("open", call.id);
    if (ended) putTab(ended.page);
  }
  if (wasOpen) return;
  if (view?.kind === "start") await openStart();
}

export async function showCall({
  call,
  page,
}: Extract<Answers["call_state"], { page: object }>) {
  const known = current().call;
  update({
    call: {
      ...(known?.id === page.id ? known : NEW_CALL),
      id: page.id,
      app: call.app,
      begunAt: Date.now() - call.seconds * 1000,
    },
  });
  if (!current().start) await loadStart();
  showPage(page);
}

const NEW_CALL = {
  trouble: "",
  delay: "",
  stage: "",
  caption: null,
  typed: null,
  isPanelOpen: false,
  isMarked: false,
  isEnding: false,
};

/** Keep the last line that was said as a note. */
export async function markLine() {
  const answer = await ask("mark", current().call?.id);
  if (!answer) return;
  if (answer.page.state === "page")
    showNewNotes(
      answer.page,
      answer.page.notes.slice(-1).map((note) => note.id),
    );
  updateCall({ isMarked: true });
  setTimeout(() => updateCall({ isMarked: false }), 500);
}

export async function saveTyped(text: string) {
  updateCall({ typed: null });
  if (!text.trim()) return;
  const answer = await ask("add_note", current().call?.id, text.trim());
  if (answer) refreshPage(answer.page);
}
