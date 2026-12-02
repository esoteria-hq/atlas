/// <reference types="vite/client" />
import type { AtlasBridge } from "../preload/bridge";

declare global {
  interface Window {
    atlas: AtlasBridge;
  }
}
