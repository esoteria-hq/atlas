// Another program holding a file on Windows, as a virus scanner, backup or sync tool does.
import { spawn } from "node:child_process";

/** Another program opens the file for reading and lets no one else open it, for `ms` or until
 * `release`: a Bun that asks Windows itself (CreateFileW, no sharing), which lets go on time where
 * a busy runner's PowerShell let go of a 100 ms hold only after a save's half second. */
export async function hold(
  path: string,
  ms: number,
): Promise<{ done: Promise<unknown>; release(): Promise<unknown> }> {
  const holder = spawn(process.execPath, [
    "-e",
    `import { dlopen, FFIType, ptr } from "bun:ffi";
     const { symbols } = dlopen("kernel32.dll", {
       CreateFileW: {
         args: ["ptr", "u32", "u32", "ptr", "u32", "u32", "ptr"],
         returns: FFIType.ptr,
       },
       CloseHandle: { args: [FFIType.ptr], returns: FFIType.i32 },
     });
     const name = Buffer.from(${JSON.stringify(`${path}\0`)}, "utf16le");
     const handle = symbols.CreateFileW(ptr(name), 0x80000000, 0, null, 3, 0x80, null);
     if (typeof handle !== "number") process.exit(1);
     console.log("held");
     setTimeout(() => symbols.CloseHandle(handle), ${ms});`,
  ]);
  const done = new Promise((resolve) => holder.on("close", resolve));
  await new Promise((resolve, reject) => {
    holder.stdout.once("data", resolve);
    void done.then(() => reject(new Error("the holder ended before it held the file")));
  });
  return {
    done,
    release: () => {
      holder.kill();
      return done;
    },
  };
}
