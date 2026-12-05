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
  for Codex, the check `model_key.use_subscription` already makes. No turn is spent. It also gives
  the command that installs the program on that computer and the one that signs it in there with
  no browser: `claude setup-token` and `codex login --device-auth` (Codex 0.172.0's own help lists
  it). Both commands come from the engine, so they are the ones its computer runs.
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

- **The commands are a Mac's or Linux's.** Only those serve another computer (install.ps1 has no
  `--listen` yet); a Windows engine would need PowerShell's.
- **Claude Code's install command is its vendor's latest**, as install.sh's own closing words
  give it; Codex's is pinned at `codex_program.KNOWN_GOOD`.
- **Not proven yet:** a real sign-in on another computer. The proof used a second engine in one
  container with no Claude or ChatGPT account.
