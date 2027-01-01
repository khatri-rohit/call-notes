/** Keeps something at the top of its list. It is filled while that is so. */
export const Pin = ({
  label,
  isPinned,
  onPress,
}: {
  label: string;
  isPinned: boolean;
  onPress: () => void;
}) => (
  <button
    type="button"
    className="pin"
    aria-label={`Pin ${label}`}
    aria-pressed={isPinned}
    title={isPinned ? "Take the pin away" : "Pin to the top"}
    onClick={(event) => {
      event.stopPropagation();
      onPress();
    }}
  >
    <svg viewBox="0 0 16 16" width="16" height="16" aria-hidden="true">
      <path d="M5.2 1.8h5.6l-.7 4.6 2.5 2.5v1.4H3.4V8.9l2.5-2.5zM8 10.3v4.2" />
    </svg>
  </button>
);
