# A self-hosted Atlas copies Traces only to the user's own Langfuse, off until they set it up

Status: accepted. Amends
`docs/adr/2026-10-17-traces-stay-in-the-profile-and-copy-to-a-private-langfuse.md`.

Atlas now runs on the user's own Mac, from a public repository with no Esoteria server behind it.
Every run's Trace still stays in the profile. A copy goes to a Langfuse only when the user sets one
up with `atlas langfuse set <address>`: their own project on Langfuse Cloud or one they host. The
address goes in config.yaml and the project's two keys in the profile's key file, and `atlas
langfuse off` takes them out. Nothing is copied by default, and Atlas never copies to a Langfuse of
Esoteria's.

The engine itself does the copy, every five seconds, and reads the address and keys at each copy.
A self-hosted install runs only `atlas serve`, so the copy in `atlas worker` never ran there. With
the copy in the engine and the settings read each time, switching it on or off needs no restart.

## Considered Options

- The installer also runs `atlas worker` as a second service: rejected. A second launch agent to
  install, restart and remove, for one loop; and the worker's other work (run alarms to
  CloudWatch) means nothing on a Mac.
- Keys only from the environment, as the installer's service gives them at start: rejected. The
  user would have to restart the engine after each `set` and `off`, and `atlas langfuse check`
  from a terminal, which lacks them, would see none.

## Consequences

- What goes is everything a run read and wrote, the user's mail and documents included, with
  secrets scrubbed and pictures recorded only as their size. The user chose where it goes, and
  Atlas deletes its copies after 90 days and with their chat.
- Traces recorded while copying was off wait in the profile and go once it is on. Copies already in
  Langfuse stay there after `off`, until the user deletes them in Langfuse.
- The span building runs on the engine's event loop. It ran in a separate process before.
