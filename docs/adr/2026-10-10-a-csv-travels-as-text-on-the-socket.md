# A CSV travels as text on the socket

The desktop sends a CSV the rep drops on Connectors to the engine as its text, in one
`rolodex.upload_csv` request on the chat socket, not as a file uploaded over HTTP: that socket is
the renderer's one way to the engine (`2026-10-09-the-renderer-owns-the-chat-socket.md`), an HTTP
route called from a `file://` page would need CORS and a second auth path, and a CSV is text. The
engine reads it in one transaction on its event loop, so a file is kept whole or not at all, and
the same file again adds nothing. The cost is a size limit of 1 MB (about 4,000 rows of a usual
CRM export), stated in the refusal: the frame stays far under the engine's and the gateway's 16
MiB, the transaction holds the profile's write lock for seconds (the worker's writes wait up to
five), and the answer comes inside the desktop's 30-second request timeout. A larger export is
split into files and dropped one by one. If reps need larger files, the reading moves to a job the
worker runs in chunks, with its progress on the Connectors page.
