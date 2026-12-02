# Notion and Obsidian are read on demand

The rep chose on-demand access without ingestion: Notion uses public OAuth and its REST API,
and Obsidian uses a selected local vault through the existing device line on Mac and Windows.
This keeps page permissions at Notion and vault access on the rep's computer, at the cost of
Notion title-only search and requiring Atlas desktop to be running for Obsidian.

A selected vault is excluded from the generic Mac Files reader even after disconnect, so choosing
it does not accidentally start the LLM wiki's background ingestion. These tools perform scoped
creation, append and targeted edits authorized by the rep's request, preserving unrelated content;
Obsidian updates pin device, vault and the read fingerprint. Deletion, renaming and blanket
replacement are outside this version. No MCP server or copied reference-project code is needed.

Local updates capture the original and use no-clobber publication to avoid overwriting a rep save
arriving after the fingerprint check. Reads verify an opened descriptor against its checked path
before reading bytes. A small local recovery marker restores an interrupted publication only
on demand; a newer public note always wins, and its captured original stays available for recovery.
This requires hard-link support for atomic updates and briefly removes the public name during
publication; serialized vault asks prevent Atlas reads observing that internal transition.
