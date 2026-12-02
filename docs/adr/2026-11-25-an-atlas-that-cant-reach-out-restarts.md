# An Atlas that can't reach out restarts

Status: accepted (2026-11-25).

For 2½ days one user's `atlas-serve@` stayed up while every new Google call waited 10 s and failed
(ESO-384): its Unix socket answered, so nothing looked down, and only a deploy's restart cleared it.
The cause, cut-off requests leaking the Google client's pool, is fixed (ESO-419). This is the net
for the next cause nobody has seen yet.

Each profile's API and worker run under systemd's watchdog (`WatchdogSec=5min`, `Restart=always`)
and ping it only from a check that does what the engine's providers do: every minute, a GET of
Google's certificates through the providers' shared Google client
(`atlas/integrations/outbound_watchdog.py`). A wedged pool, stuck lookups or a blocked event loop
all stop the pings. When the shared client fails, the check asks again on a fresh connection in a
thread of its own, outside the event loop's pools and executor, but through the same proxy and
with the same certificates as the shared client (httpx's, from the environment as the providers'
clients take them), so a cause every profile shares, such as a proxy in the key file that stopped
answering or a missing certificate, fails both and reads as the server's. A fresh request that
outlives its 30 s goes on alone, and no other starts until it ends:

- **It gets through:** only this process is stuck. After five minutes of that, the check logs an
  ERROR naming how long, the host and the step that failed, writes every thread's stack and what every task awaits to the journal, and
  sends `WATCHDOG=trigger`. systemd aborts the engine (SIGABRT, `faulthandler` writing the threads
  again) and starts it again.
- **It fails too:** the server's own network is down, for every profile at once. Restarting them
  all together would not bring it back and would start every engine at once, which deploys stagger
  on purpose. So the check goes on pinging, for two hours: past that, a restart may still clear
  what a fresh connection from this process shares with the stuck one (its file descriptors, its
  process). Each process waits a random further while of up to ten minutes first, so a server
  whose network stays down doesn't restart every profile in the same minute.

The worker gets the same check, though no built-in job is left for it to run
(`builtin_jobs()` is empty): it still catches a worker whose event loop is blocked or whose
process lost the network, before a job kind comes back to need either, and its looks copy Traces
and run metrics out over the network.

The check doesn't pause for Forget everything (`BackgroundLoops.start(pauses=False)`): it reads none
of the user's data, and a pause would have systemd restart the engine midway. It reads systemd's
`NOTIFY_SOCKET`, `WATCHDOG_USEC` and `WATCHDOG_PID`, the one exception to "ATLAS_HOME is the only
environment variable the engine reads", since that is how systemd hands its watchdog over; without
them (a developer's engine, the tests, `profilectl`'s one-off commands) the check doesn't run. The
units set `LimitCORE=0`: a core of a user's engine would put their mail and keys on disk, and the
journal already has the stacks.

## Considered Options

- **Restart on any failed check after a grace, with no fresh connection.** A short grace restarts
  every profile together whenever the server's network blips; a long one leaves a wedged user
  waiting.
- **`Type=notify` with `READY=1` once the engine listens**, so the watchdog counts from readiness.
  It changes what `systemctl start` waits for in every deploy and `profilectl` command, and puts a
  start timeout on the engine. Five minutes covers the start as it is (about 15 s measured) many
  times over, so `Type=simple` stays.
- **A watchdog thread that pings on a timer.** It goes on pinging while the event loop or the
  pool is stuck, which is the case to catch.
