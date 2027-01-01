import { calm } from "./utils";

const TRAVEL_MS = 420;

/** Draw the yellow over marked words, from left to right. */
export function swipe(mark: Element) {
  if (calm()) return;
  mark.animate([{ backgroundSize: "0% 100%" }, { backgroundSize: "100% 100%" }], {
    duration: Math.min(900, 260 + (mark.textContent ?? "").length * 9),
    easing: "ease-out",
    fill: "backwards",
  });
}

const noteElements = () => [...document.querySelectorAll<HTMLElement>("[data-n]")];

/** Remember where every note is. Call the result after drawing, and each note travels from
 * there to its new place, while what is new appears. */
export function rememberNotes() {
  const places = new Map(
    noteElements().map((element) => [element.dataset.n, element.getBoundingClientRect()]),
  );
  return (appearing: string) => {
    if (calm()) return;
    for (const element of noteElements()) {
      const from = places.get(element.dataset.n);
      if (!from) continue;
      const to = element.getBoundingClientRect();
      const start = `translate(${from.left - to.left}px,${from.top - to.top}px)`;
      element.animate([{ transform: start }, { transform: "none" }], {
        duration: TRAVEL_MS,
        easing: "cubic-bezier(.3,.8,.3,1)",
      });
    }
    for (const element of document.querySelectorAll(appearing))
      element.animate([{ opacity: 0 }, { opacity: 1 }], { duration: TRAVEL_MS });
  };
}
