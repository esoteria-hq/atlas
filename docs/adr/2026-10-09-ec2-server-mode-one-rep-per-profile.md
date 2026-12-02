# EC2 server mode, one rep per profile

The engine runs on our EC2 server, one profile per rep: a Linux user with a 0700 home and its own
SQLite database, behind a gateway that maps bearer tokens to profiles (the old Atlas model). The
OS user is the privacy boundary because Atlas reads each rep's raw email; team features will sit
above profiles rather than merging them. The desktop holds no keys, prompts or agent code.

## Consequences

Profiles are isolated from each other and from the internet, not from admins: anyone with root
on the server can read every rep's mail, chats and memory. We accept this because the worker
reads a rep's mailbox while their laptop is off, so the server must hold their tokens; keeping
data sealed from admins would mean giving up proactive work. Root stays limited to named admins.
