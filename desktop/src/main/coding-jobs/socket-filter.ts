// The seccomp filter a Linux job's box runs under (`linux-box.ts`): opening a local (Unix) socket
// fails with EACCES, so nothing in the box reaches a program outside it through one, as the X
// server's abstract socket, IBus's, Docker's or LXD's, which bubblewrap's mounts can't hide
// (docs/adr/2026-12-05-a-coding-job-on-linux-is-boxed-by-bubblewrap.md). A socket pair stays: it
// only joins the job's own processes (Node's child IPC, Python's multiprocessing).

/** Each processor's seccomp audit architecture and its `socket` system call's number. */
const ARCHES: Record<string, { audit: number; socket: number }> = {
  x64: { audit: 0xc000003e, socket: 41 },
  arm64: { audit: 0xc00000b7, socket: 198 },
};

const LOAD_WORD = 0x20;
const JUMP_IF_EQUAL = 0x15;
const JUMP_IF_AT_LEAST = 0x35;
const RETURN = 0x06;

const ALLOW = 0x7fff0000;
const FAIL_WITH = 0x00050000;
const EACCES = 13;
const ENOSYS = 38;
const AF_UNIX = 1;
/** Where `struct seccomp_data` keeps the call's number, its architecture and its first
 * argument's low word (both processors are little-endian). */
const NUMBER = 0;
const ARCH = 4;
const FIRST_ARGUMENT = 16;
/** x86-64's x32 calls, numbered from here, would reach `socket` by another number. */
const X32 = 0x40000000;
/** io_uring's setup, the same number on both processors: a ring opens sockets itself, where no
 * seccomp filter sees it. Without one, programs (Node's libuv among them) use the usual calls. */
const IO_URING_SETUP = 425;

/** The classic BPF program bubblewrap's `--seccomp` takes for a computer with processor `arch`
 * (Node's `process.arch`), or null where there is none. A call of any other architecture (a
 * 32-bit program's) fails as though the call weren't there. */
export function socketFilter(arch: string): Buffer | null {
  const known = ARCHES[arch];
  if (!known) return null;
  const program: [number, number, number, number][] = [
    [LOAD_WORD, 0, 0, ARCH],
    [JUMP_IF_EQUAL, 0, 8, known.audit],
    [LOAD_WORD, 0, 0, NUMBER],
    [JUMP_IF_AT_LEAST, 6, 0, X32],
    [JUMP_IF_EQUAL, 5, 0, IO_URING_SETUP],
    [JUMP_IF_EQUAL, 0, 3, known.socket],
    [LOAD_WORD, 0, 0, FIRST_ARGUMENT],
    [JUMP_IF_EQUAL, 0, 1, AF_UNIX],
    [RETURN, 0, 0, FAIL_WITH | EACCES],
    [RETURN, 0, 0, ALLOW],
    [RETURN, 0, 0, FAIL_WITH | ENOSYS],
  ];
  const filter = Buffer.alloc(program.length * 8);
  program.forEach(([code, ifTrue, ifFalse, value], at) => {
    filter.writeUInt16LE(code, at * 8);
    filter.writeUInt8(ifTrue, at * 8 + 2);
    filter.writeUInt8(ifFalse, at * 8 + 3);
    filter.writeUInt32LE(value, at * 8 + 4);
  });
  return filter;
}
