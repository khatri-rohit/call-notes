import type { Method } from "../contract";

export type ToastFn = (text: string, time?: number) => void;

/** Ask Python. A problem is shown, and the answer is then null. */
export async function api(
  name: Method,
  toast: ToastFn,
  ...args: unknown[]
): Promise<Record<string, unknown> | null> {
  let answer: Record<string, unknown>;
  try {
    const fn = window.pywebview?.api?.[name];
    if (!fn) throw new Error("no api");
    answer = (await fn(...args)) as Record<string, unknown>;
  } catch {
    answer = { error: "That did not work. Try again." };
  }
  if (answer.error) {
    toast(String(answer.error), 7000);
    return null;
  }
  return answer;
}