// What the app's words call the computer it runs on: a Mac, a PC or a computer
// (`../shared/computer-word.ts`).
import { computerWordOf } from "../shared/computer-word";

export const COMPUTER = computerWordOf(process.platform);
