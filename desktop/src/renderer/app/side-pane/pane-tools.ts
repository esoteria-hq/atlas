// The place in the side pane's top bar where what it shows puts a key of its own (a Canvas's Point
// at a part), so the preview below keeps the whole pane; null outside the pane.
import { createContext } from "react";

export const PaneTools = createContext<HTMLElement | null>(null);
