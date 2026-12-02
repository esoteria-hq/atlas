// Whose sharing is open beside a chat (.scratch/files-and-documents/issues/20): a file card's Share
// opens the file in the side pane with its Share panel, and the pane's Share key opens and closes
// it. What Atlas did's Share key (FileKeys.tsx) opens and closes it too, and closing the file, there
// or in the pane, lets it go.
import { atom } from "nanostores";

export const $sharingNext = atom<string | null>(null);
