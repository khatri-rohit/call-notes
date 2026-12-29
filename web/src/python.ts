import type { Answers, PythonEvent } from "./contract";
import { notify } from "./toast";

type Failure = { error: string };

declare global {
  interface Window {
    /** Python, once the window is connected to it. */
    pywebview?: {
      api: {
        [Question in keyof Answers]: (
          ...args: unknown[]
        ) => Promise<Answers[Question] | Failure>;
      };
    };
    receive: (event: PythonEvent) => void;
  }
}

const isFailure = (answer: object): answer is Failure => "error" in answer;

/** Ask Python. A problem is shown to the user, and the answer is then null. */
export async function ask<Question extends keyof Answers>(
  question: Question,
  ...args: unknown[]
): Promise<Answers[Question] | null> {
  const answer = await window
    .pywebview!.api[question](...args)
    .catch((): Failure => ({ error: "That did not work. Try again." }));
  if (!isFailure(answer)) return answer;
  notify(answer.error, 7000);
  return null;
}
