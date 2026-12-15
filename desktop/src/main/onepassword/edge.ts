// Main-process IPC handler for window.atlas.onepassword.detect().
import type { OnePasswordDeviceDetection } from "../../shared/onepassword";
import { onepasswordEdge } from "../../preload/edges/onepassword";
import { answer } from "../answer";
import { detectOnePassword } from "./detect";

export function answerOnePassword(
  detect: () => Promise<OnePasswordDeviceDetection> = () => detectOnePassword(),
): void {
  answer(onepasswordEdge, {
    detect: () => detect(),
  });
}
