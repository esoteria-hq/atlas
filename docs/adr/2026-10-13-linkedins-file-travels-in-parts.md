# LinkedIn's connections file travels in parts

LinkedIn's download is a zip, and a rep can have up to 30,000 connections (about 4 MB of
Connections.csv). The desktop opens the zip in the window and sends Connections.csv's text on the
chat socket as a CSV does (`2026-10-10-a-csv-travels-as-text-on-the-socket.md`), but a file of more
than 1,000 connections goes as several `rolodex.upload_linkedin` requests, each with the header
and `continues` after the first, one after another. Each part is read in its own transaction, well
inside the desktop's 30-second request timeout and without holding the engine's loop or the write
lock for long; sending the zip whole (base64 on the socket) or the whole file in one request would
not be. The cost: a file is no longer kept whole or not at all. A part that fails leaves the parts
before it stored, which is safe because the same file again finds everyone it added and adds
nothing; the engine counts a file's connections across its parts (`linkedin_files`). If files grow
past what parts can carry, the reading moves to a job the worker runs, as the CSV ADR says.
