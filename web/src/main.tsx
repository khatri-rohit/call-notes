import { createRoot } from "react-dom/client";
import "@ui/style.css";
import { App } from "./App";

const root = createRoot(document.getElementById("root")!);
const show = () => root.render(<App />);

// Python can be connected before or after this script runs.
if (window.pywebview) show();
else window.addEventListener("pywebviewready", show, { once: true });
