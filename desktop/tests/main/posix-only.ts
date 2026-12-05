// Tests of what the app wires on the Mac alone (Files, Commands' runner and Project folders,
// src/main/device/index.ts) that drive a real folder by POSIX paths, or a POSIX shell, skip on
// Windows (`it.skipIf(ON_WINDOWS)`), where that code never runs; they run on the Mac and Linux.
export const ON_WINDOWS = process.platform === "win32";
