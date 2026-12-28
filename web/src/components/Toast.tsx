export function Toast({ text }: { text: string }) {
  return (
    <div id="toast" role="status">
      {text}
    </div>
  );
}