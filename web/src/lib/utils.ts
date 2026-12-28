/** Escape text before it is shown in HTML. */
const ESCAPES: Record<string, string> = {
  "&": "&amp;",
  "<": "&lt;",
  ">": "&gt;",
  '"': "&quot;",
  "'": "&#39;",
};

export const esc = (text: unknown) =>
  String(text ?? "").replace(/[&<>"']/g, (c) => ESCAPES[c] ?? c);

export const calm = () => matchMedia("(prefers-reduced-motion:reduce)");

export const mmss = (seconds: number) => {
  const t = Math.max(0, Math.floor(seconds));
  const h = Math.floor(t / 3600);
  const two = (n: number) => String(n).padStart(2, "0");
  return h
    ? `${h}:${two(Math.floor(t / 60) % 60)}:${two(t % 60)}`
    : `${Math.floor(t / 60)}:${two(t % 60)}`;
};

export const amount = (v: number | string) =>
  Number(v).toLocaleString("en", { maximumFractionDigits: 2 });

export const highlight = (text: string, search: string) => {
  const bits = (search || "")
    .trim()
    .split(/\s+/)
    .filter(Boolean)
    .map((word) => word.replace(/[.*+?^${}()|[\]\\]/g, "\\$&"));
  if (!bits.length) return esc(text);
  return esc(text).replace(
    new RegExp(`(${bits.join("|")})`, "gi"),
    "<mark>$1</mark>",
  );
};

export const cap = (text: string) =>
  text ? text[0].toUpperCase() + text.slice(1) : text;