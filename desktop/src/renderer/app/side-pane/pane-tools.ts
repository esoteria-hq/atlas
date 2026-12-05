// The place in the side pane's top bar where what it shows puts a key of its own.
import { createContext } from "react";

export const PaneTools = createContext<HTMLElement | null>(null);
