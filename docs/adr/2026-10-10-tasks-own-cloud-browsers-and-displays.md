# Tasks own browsers, displays and folders on one rep computer

The folder part is superseded by `docs/adr/2026-10-31-one-home-folder-on-the-cloud-computer.md`:
every task shares one home folder. Browsers and displays stay task-owned, but a task may use
another's: a computerUse Subagent its parent's
(`docs/adr/2026-10-30-computeruse-drives-its-parents-browser.md`) and, on Atlas's Chrome, a chat's
message the one its previous message used
(`docs/adr/2026-12-07-a-chats-next-message-carries-on-in-its-chrome.md`).

Keep one EC2 identity per rep while allocating a bounded pool of independent Chrome processes and private Linux displays per durable task. Sharing a Chrome process or writable profile would let concurrent chats change each other's tabs and account; separate processes cost more memory but enforce ownership at the driver and operating-system boundaries. Task execution epochs fence older owners before dispatch and after responses. Browser profiles, tabs and login holds persist through eviction and restart; deleted tasks leave a fence tombstone so stale requests cannot recreate their data.
