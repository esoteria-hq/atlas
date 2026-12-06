# A plan for Atlas on another computer is set up there

Status: accepted (2026-12-05).

The Claude and ChatGPT plans run through the user's own Claude Code or Codex on the computer the
engine runs on (`docs/adr/2026-11-29-a-self-hosted-atlass-chat-runs-on-the-users-claude-subscription.md`,
`...-chatgpt-subscription.md`). Which AI should Atlas use? asked the desktop's main whether each
program was installed and signed in, and its Set it up installed the program and opened its
sign-in through main (`docs/adr/2026-11-30-the-mac-apps-first-launch-sets-up-a-self-hosted-atlas.md`).
Main runs on the app's computer. Once the app connects to Atlas on another computer by a connect
code (`docs/adr/2026-12-05-the-app-connects-to-atlas-on-another-computer-by-a-connect-code.md`),
the rows said what was on the laptop, and Set it up put the program and its sign-in on the laptop,
where the engine never looks.

## Decision

- **The engine says what is on its own computer.** `model_key.programs` answers, for each plan,
  whether its program is missing, installed but not signed in to the plan, or signed in, as the
  program itself says: `claude auth status --json` for Claude Code, and Codex's own `account/read`
  for Codex, the check `model_key.use_subscription` already makes. No turn is spent. Claude Code
  is asked with the token the user pasted, when there is one; it calls that sign-in
  `oauth_token`, and it counts as signed in like its own `claude.ai`. It also gives
  the command that installs the program on that computer and the one that signs it in there with
  no browser: `claude setup-token` and `codex login --device-auth` (Codex 0.172.0's own help lists
  it). Both commands come from the engine, so they are the ones its computer runs, in its own
  shell: PowerShell on a PC, a POSIX shell on a Mac or Linux.
- **The installs are pinned as the desktop's are.** Claude Code's command downloads the build of
  `plan-installs.ts`'s version for that computer, checks it against the same SHA-256 and runs its
  own `claude install <version>`, as the desktop does. Anthropic's install.sh can't stand in: given
  a version it still downloads and runs the latest build, which then installs the version asked
  for. On a PC, Codex's command does what the desktop does there: the pinned Windows build,
  checked, put at `~\.local\bin\codex.exe`; Codex's own install.ps1 puts it in a folder the engine
  doesn't look in. On a Mac or Linux, Codex's own install.sh takes the pinned version and checks
  its download against that release's digest. The engine keeps its own copy of the version and
  sums (`plan_installs`), and a desktop test holds it equal to `plan-installs.ts`. Each command
  is one line that fails as a whole: a download that fails or doesn't match its sum runs nothing,
  and the command removes the download and ends with a failing status, so a script or `&&` after
  it stops. A POSIX line downloads to a file before running it instead of piping into `sh`,
  which exits 0 on an empty download. The sign-in
  command names the program where the engine found it, or where the install put it: neither
  installer puts it on the PATH of the shell it ran in.
- **Only for Atlas on another computer.** With the engine at this computer's own address, Which
  AI asks main as before, and Set it up installs and signs in here. Nothing changes there.
- **Elsewhere, the app shows the steps to run there.** The rows read the engine's answer and name
  the other computer as Settings › Where Atlas runs does. Set it up opens "Setting up your … plan
  on <computer>": install, with its command, then sign in, each ticked once the engine says it is
  done, and Check again asks once more. Claude's sign-in has a box for the token `claude
  setup-token` prints, which `model_key.use_subscription` keeps as it already does from Settings ›
  Model. Codex's device sign-in prints a page and a code, which the user opens on any computer.
  The app never opens a browser or starts a program for a plan on this computer while Atlas runs
  on another.

## Considered options

- **The engine installs the program and runs its sign-in.** The app would need no terminal on
  the other computer, but the engine would carry its own copy of the pinned downloads, their sums
  and the device sign-in's output, and the user already ran `atlas connect` in a terminal there to
  get the code. Left for later.
- **Keep main's answer and only change the words.** The rows would still say what is on the
  laptop, and Set it up would still install it there.
- **The setup-token made on the app's computer.** Claude Code would have to be installed on the
  laptop as well as on the engine's computer, which still needs its own Claude Code to run the
  plan.

## Consequences

- **A PC serving another computer gets PowerShell.** install.ps1's `-Listen` lets a Windows engine
  serve the app elsewhere, and the engine picks the commands by its own computer.
- **A new pin is made in two places,** `plan-installs.ts` and `plan_installs`; the desktop test
  fails until both agree.
- **Not proven yet:** a real sign-in on another computer. The proof used a second engine in one
  container with no Claude or ChatGPT account.
