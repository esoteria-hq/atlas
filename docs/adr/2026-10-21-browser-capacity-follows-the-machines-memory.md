# Browser capacity follows the machine's memory

Supersedes the fixed limit in `2026-10-17-browser-capacity-fits-the-initial-cloud-computer.md`.

That decision set the installed service's `--browser-limit` to two because four retained
browsers ran the 4 GB machine out of memory, while two left about 2.5 GB free. A fixed two also
holds a larger machine to two: parallel chats and Atlas's research helpers then wait their turn
("the cloud computer is still busy"), which the 2026-10-20 ten-account run hit with three helpers.

The installed service now passes `--browser-limit auto`: one task browser per 1.5 GiB of the
machine's memory once 1 GiB is kept for the service, the terminal and the desktop, never fewer
than two or more than eight. That is two on the initial 4 GB machine (as before) and four on
8 GB. The 1.5 GiB is the 4 GB measurement's own figure, not a measurement of larger machines:
record pressure and failures on each new size as before. A number still sets the limit
outright, and the standalone CLI/library default stays four.
