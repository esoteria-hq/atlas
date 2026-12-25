// What `atlas-verify.mjs help` prints: every command and flag of verify-atlas's driver.
import { FAULT_NAMES } from "./faults.mjs";

export const HELP = `atlas-verify.mjs <command> [--run <id>]   (every command but up acts on the latest run)

  up [--no-build] [--onboarding] [--fixture productivity|first-discovery|hosted-mcp|four-apis|nine-apis|own-key|image|own-app|built-in|own-slack|rolodex|live-productivity|live-first-look|live-crm|live-briefs|live-suggestions|two-macs|switched-off-computer|money-apps|coding-jobs|two-plans]   start a throwaway Atlas:
                                profile, engine, built desktop app; --onboarding opens it on onboarding, as a
                                computer that hasn't onboarded; --fixture runs the engine on scripted model and
                                supplier transports (productivity: proactive cards;
                                first-discovery: mail onboarding without questions; two-macs: a Mail draft
                                with two stand-in Macs on the device line; switched-off-computer: a cloud computer
                                switched off behind a stand-in broker, for timing deletes); live-productivity
                                live-crm (a call's Deal update over a synthetic HubSpot and calendar)
                                live-briefs (a daily meeting's briefs over a synthetic Google, its clock moved
                                by \`fixture before <day> <minutes>\`) and live-suggestions (one corpus user's
                                day on a synthetic Google: features/suggestions.md)
                                use the real billed model with synthetic providers.
  up --cloud-binding <private-json>   real model and cloud computer, with a private test broker socket
  up --as-rep                   the app as a rep's install shows it: developer mode off (no Task details or
                                costs)
  up --real-helper              the voice keys as this Mac has them: the built helper
                                (desktop/native/mac/.build/debug/atlas-helper), or the key-trouble line when
                                none is built; without it a stand-in helper arms the keys (key-helper.mjs)
  up --self-hosted              the run's engine as the Atlas this computer's installer set up: client.json says
                                self_hosted, and a stand-in install folder lets Signed out's Sign in on this
                                computer run this checkout's atlas setup (stand-in-install.mjs)
  up --keep <name>              a profile that outlives its runs, for real accounts: .verify/kept/<name>/home,
                                engine on 127.0.0.1:8700 (the accounts' registered development return
                                address); sign each account in once by hand, later runs reuse it
  up --app <executable>         drive a packaged smoke build (a Linux AppImage) as built instead of
                                desktop/out: no build, its own sandbox choice, no say or stand-in helper;
                                a release quits when started with the debugging port the driver needs
  up --installed <profile>      the app on a profile scripts/install.sh made (its ATLAS_HOME), against the
                                engine its service runs; starts no engine, and down keeps the profile
  up --first-launch             the app on a profile never set up and no engine: Welcome, and Get started
                                runs scripts/install.sh into the run's profile
                                (ATLAS_INSTALL_FROM names the code's folder); down uninstalls what it
                                set up. Only in a throwaway place: a container with systemd, or a Mac
                                with no Atlas installed
  doctor                      is this run worth driving? exits 1 with the failed checks
  title                         the main window's title and address
  click <role> <name> [--exact] [--right]   --right right-clicks (a chat row's menu in the rail)
                                click, click-undo, fill, select, text and screenshot fail once their
                                target is missing from a page that has been still for 3 s, naming what
                                is there; --timeout <ms> waits that long instead
  disclose <words> [--in <role>:<name>]   open a disclosure (<details>) by its summary's exact words
  click-undo <role> <name> [--exact] [--undo <name>] [--undo-in <role>:<name>]   click, then its exact Undo in one attachment
  fill <role> <name> <value> [--exact] [--label]  --label uses the associated input label
  select <role> <name> <option label> [--exact]   choose a native select option by visible label
  press <key>                   a key on the main window (Playwright names: Enter, Escape, Meta+k)
  screen-input click <x> <y> --public-screen   click the live cloud canvas at fractions 0..1
  screen-input press <key> | type <public-text> --public-screen   credential-free demonstrations only
  wait <role> <name> [--exact] [--gone | --enabled] [--timeout <ms>]
  see <text> [--exact] [--gone] [--timeout <ms>]   wait for words on the page (toasts, empty states)
  text <role> <name> [--exact]  the element's visible text
  count <role> <name> [--exact] how many elements match
  snapshot <path>               the main window's accessibility tree -> evidence/<path>.aria.txt
  screenshot <path> [<role> <name>]   the main window -> evidence/<path>.png, scrolled to that element
  record start <path> | stop    a video of the main window -> evidence/<path>.gif and .mp4 (needs ffmpeg);
                                for what pictures can't show: an animation, a timing, a flow
  frames <video> [--count <n>] [--cols <n>] [--out <path>]   extract evenly spaced timestamped frames from
                                a .mp4, .gif, or .webm into one contact-sheet PNG (<stem>-frames.png by
                                default; needs ffmpeg/ffprobe) so you can inspect the clip visually
  audio-check <audio>           inspect an audio file with ffprobe/ffmpeg (duration, channels, sample rate,
                                mean/max dB, silent/clipped flags) as JSON
  publish <evidence file>...    upload a run's pictures and videos into this repo (refs/evidence/) and
                                print the markdown for the PR's Before and after; any run. Where
                                GitHub's API is refused (a cloud session), or with --upload, through
                                a branch evidence-upload/<name> that CI moves under refs/evidence/
  rpc <method> [<params-json>]  one JSON-RPC call on the engine's /ws, as the desktop makes it
  say <words> [--over-app <name>]   a finished Compose press over Atlas, or capture of this exact front app
                                  with --over-app (no key, no microphone); prints what the words did
  say-undo <words> [--undo <name>] [--undo-in <role>:<name>]   say, then its exact Undo in the same page attachment
  menu <item id> [<answers>]    chooses the app menu's item by id as a click would (help-debug-report,
                                help-send-feedback, view-*, nav-*); the menu bar is out of CDP's reach.
                                help-debug-report dialogs take chat=include|words|logs|cancel,
                                save=<evidence name>|cancel, then=done|show|issue. Verify runs only
  capsule show <state>          the capsule window shows a plain view (listening, listening-bead, working,
                                answer, notice, hidden) as a press would; prints its state. Verify runs only
  capsule state                 the capsule window's bounds, opacity, view, work area and press timings
  capsule screenshot <f>/<s>    the capsule's own page over CDP, transparent background, into evidence/
  capsule pressing on|off       tells Atlas's window the Compose key is down or up, as a press over it does
  capsule holds on|off          tells Atlas's window whether the capsule holds questions (hiding say hints)
  capsule press <key>           clicks a named button inside the capsule window (e.g. Close)
  upload <label> <path>         choose a file through its accessible native input
  fixture evidence [<path>]     a fixture run's scripted model calls and supplier requests -> evidence/<path>.json
  fixture settle                a fixture run waits until no task is ready or running
  fixture connect | <scenario> [<json>]   named fixture sign-ins and scripted scenarios; in the
                                productivity fixture, clock '{"minutes": 31}' runs the engine's clock that
                                far ahead ('{"minutes": 0}' puts it back)
  fixture coding-job <action> [<json>]   coding-jobs fixture controls: seed-running, seed-diff,
                                seed-auth-expired, advance, state, or connect (features/coding-jobs.md)
  fixture computer sleep | idle | state   the productivity fixture's cloud computer, behind the real
                                machine broker: sleep puts it to sleep now (root's sleep, which the engine
                                hears at once), idle runs the broker's idle sleep, state prints the broker's
                                record, the machine and what the engine last told each chat; hold-stops holds its
                                answer to a run's Stop until release-stops
  fault ${FAULT_NAMES}
                                make a throwaway run misbehave on purpose (features/README.md, Fault
                                switches); never a kept profile
  reload                        reload the main window, so it reads again what was seeded under it
  restart engine|app            stop the engine (same port) or the app (new DevTools port) and start it
                                again on the same profile; not for --keep or --cloud-binding
  seed                          the sample world: writes seed-contacts.csv's people, companies, deal and
                                topic pages directly (seed-rolodex.py) and records the file read, adds
                                seed-world.py's cards, then reloads
  explore [--time-limit 10m]    Bombadil clicks, types and reloads through the main window at random,
                                checking explore/atlas.ts's rules at every step; a scripted fixture run on
                                Linux only (infra/verify-linux/verify explore); exits 2 when a rule broke
                                or a resource floor leaked
  explore --reproduce <dir>     replay a saved trace directory instead of random exploration
  explore-case <case>           approvals, chats or routines on a fresh seeded productivity run
  trace <path> [--ms 3000]      capture a Chrome DevTools performance trace of the main window into
                                evidence/<path>.trace.json and print long tasks, frame-budget hits and TBT
  heap <path> [--diff <file>]   force V8 GC, save a .heapsnapshot into evidence/<path>.heapsnapshot,
                                print top constructors and, with --diff, constructor growth vs an earlier one
  down [--forget]               stop the run's processes and delete its profile (a kept profile stays
                                unless --forget); evidence stays

  --viewport <width>x<height>    emulate a renderer viewport for this command (e.g. 900x760)
  --in <role>:<name>            look only inside that element, matched exactly (e.g. --in navigation:Atlas,
                                the rail), when a name appears twice on the page
  --nth <n>                     the nth action match (0 first), when two elements share a name and a place
  --undo <name>                 exact Undo button name for click-undo/say-undo (default: Undo); --in and
                                --nth apply to the action, while Undo searches the whole page unless scoped
  --undo-in <role>:<name>       scope Undo lookup for click-undo/say-undo (e.g. --undo-in "region:Post in #deals"
                                when more than one Undo button is on screen)`;
