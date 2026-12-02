# Native apps and the Dock

Native observations (`computer.py`), the native apps and their defaults, the Dock (`dock.py`), a Chrome window seen natively, and a refused Dock launch's message. Moved from `cloud_computer/AGENTS.md`.

- `computer.py` owns recent one-use native observations and focused-window validation. Their authority includes human-control epoch and task execution fence. Observations go to transient vision calls; requested guarded deliverables are published. Reobserve after every input.

- Native app launch uses Xfce Terminal, Thunar Files, Mousepad and LibreOffice. Public GTK/Xfce
  defaults live read-only under the provisioned desktop; task-local preferences stay private.
  Xfce Terminal remains an unverifiable surface: automation/capture must refuse it, including
  when it is behind another native window. The default dock contains Chrome, Terminal, Files and Editor and uses installed icons. Native
  office apps remain explicitly launchable and the headless conversion backend stays installed.
  Provisioning installs the original Atlas Openbox decoration and preserves native controls.

- `dock.py` gives each task display its desktop when the service has one (`serve --desktop`,
  default `/opt/cloud-computer/infra/desktop`): the wallpaper, a tint2 dock whose buttons run
  `cloud-computer launch <app>`, and a 0600 launch socket that answers them. `rep_launch.py` opens
  a dock app only while the user holds control: a native app through `terminal.open_app` with the
  task's session (Hand back stops it), Chrome brought to the front. Dock activation intersects
  class matches with the window manager's client list, so hidden
  helpers never count as app windows. Native readiness also activates an existing or minimized
  window. Running native launch receipts are reused; an explicit reopen after exit or Hand back
  gets a fresh command identity without changing the prior receipt. A dock success waits for focus.
  `verify_surface` passes the
  dock only by the window ids recorded as it started; anything else unknown fails closed
  (`docs/adr/2026-10-12-the-rep-opens-task-apps-from-a-dock-on-the-cloud-computer.md`).

Native observation of a recognized Chrome window returns a typed browser-surface refusal
before capture. Unknown native windows retain an ordinary unsupported-app refusal. The engine
uses that classification to select ReadPageElements/browser_observe/browser_drag_pixel; it does
not weaken capture, credential, task, control or one-use observation checks.

A refused dock CLI launch shows its bounded explanation with the installed X message utility
on that same display, retaining stderr if the message cannot be shown.
