# The kinds of file Atlas reads are one leaf table

Status: accepted.

The endings Atlas reads beyond pictures, audio and Office (data, web pages, code, notebooks, email
files) were written out three times: the files a rep may send (`store.message_files.KINDS`), the
common reader (`integrations.file_text`) and a published file's preview (`store.published_files`),
and the renderer kept a fourth copy by hand, so adding a kind meant four edits that could
disagree. They are now one table, `atlas/file_kinds.py`, and the renderer's composer takes the store's `KINDS` as
`MESSAGE_FILES`, generated into `desktop/src/contract/generated.ts` with the wire contract. The
store and the integrations both read the table, and neither may import the other, so it is a leaf
that imports nothing of Atlas, kept so by its own import-linter contract in `pyproject.toml` ("The
endings of the kinds of file Atlas reads are a leaf the store and the reader share").
