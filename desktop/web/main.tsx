// The website: the desktop's main window in the rep's browser at the server's own address, with
// window.atlas the web bridge (bridge.ts) and the chat socket on the website's own origin, its key
// in a cookie the page never reads (docs/adr/2026-10-17-the-website-keeps-its-key-in-a-cookie.md).
// The gateway serves it (atlas/gateway/website.py); `bun run web:build` builds it into web/dist.
import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import { MainWindow } from "../src/renderer/app/MainWindow";
import { initTheme } from "../src/renderer/store/theme";
import { webBridge } from "./bridge";

window.atlas = webBridge();
initTheme();
const root = document.getElementById("root");
if (!root) throw new Error("index.html is missing #root");
createRoot(root).render(
  <StrictMode>
    <MainWindow />
  </StrictMode>,
);
