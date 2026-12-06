// What the copy calls a computer by its system, as Node names it: a Mac, a PC on Windows, a
// computer on Linux. The window's is `renderer/lib/platform.ts`' `computerWord`.
export type ComputerWord = "Mac" | "PC" | "computer";

export const computerWordOf = (platform: string): ComputerWord =>
  platform === "win32" ? "PC" : platform === "linux" ? "computer" : "Mac";
