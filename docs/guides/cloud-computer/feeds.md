# Feed reads

`/feeds/read` and the feed modules, which read public research's feeds without a browser. Moved from `cloud_computer/AGENTS.md`.

feed_routes exposes authenticated lease-fenced /feeds/read without allocating a browser. feed_network pins checked public DNS addresses while retaining verified TLS names. feed_reader bounds redirects, time, encoded/decoded bytes and exact-target validators; feed_xml accepts RSS 2/Atom and rejects DTD/entities/XInclude. These modules cannot import browser-use or the engine. No provider credentials or browser cookies enter feed transport. See docs/specs/2026-10-11-public-research-connections.md.
