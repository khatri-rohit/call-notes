import type { Part } from "../lib/utils";

/** A text in which some parts are marked in yellow. */
export const Marked = ({ parts }: { parts: Part[] }) =>
  parts.map(({ text, isMarked }, index) =>
    isMarked ? <mark key={index}>{text}</mark> : <span key={index}>{text}</span>,
  );
