# Message files travel in chunks on the socket

The files the rep sends with a chat message go to the engine over the renderer's chat socket, in
chunks of at most 1 MiB (about 1.33 MiB once base64; `message_file.start`, `message_file.write`,
`message_file.finish` with the file's SHA-256), before `prompt.submit` names them. The socket is
the renderer's one way to the engine (`2026-10-09-the-renderer-owns-the-chat-socket.md`) and its
CSP lets it reach nothing else; an HTTP upload route would need CORS and a second auth path from a
`file://` page, as `2026-10-10-a-csv-travels-as-text-on-the-socket.md` found. Unlike a CSV, a
message's files are up to 10 of 25 MB each, a recording up to 200 MB, and binary, so one request
each won't do: chunks keep every frame far under the engine's and the gateway's 16 MiB, each
request well inside the desktop's 30-second timeout, and the event loop free between them. The
cost is base64's third more bytes and one round trip a chunk, about 25 for the largest document
and 200 for the longest recording. The engine keeps a file only when its size
and digest match what the desktop said, so a dropped connection leaves an upload the rep sends
again, never half a file. The renderer holds a file whole while it goes, as WebCrypto's SHA-256
takes the whole of it. If uploads become slow for reps far from the server, a resumable HTTP
upload through main (which can reach the server directly) is the next step.
