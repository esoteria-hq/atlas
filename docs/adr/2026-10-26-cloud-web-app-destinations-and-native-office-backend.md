# Cloud web-app destinations and native office backend

A named Google Docs, Sheets or Slides task keeps that destination through a capable connected
API or the cloud browser. A local LibreOffice document is a different deliverable. A connected
API does not establish a browser login; browser authentication still uses private Take over
and explicit Hand back. Creating a downloadable file does not require a web-app sign-in.

The default dock contains Chrome, Terminal, Files and Editor. LibreOffice remains installed for
explicit local office editing and headless conversion, so existing document workflows remain
available without presenting Writer/Calc as the default substitute for a web app. Original Atlas
Openbox decoration and installed native icons keep standard controls and consistent appearance.

We retain the Ubuntu 22.04 hibernation image contract. A Debian 13 migration needs its own
compatibility and maintenance evaluation; newer office software alone does not justify changing
the sleep/recovery platform. Chrome is independently refreshed from Google's official stable
repository during both install and release update, without clearing browser profiles.

Cloud files stay task isolated. Before ending a turn that will continue later, Atlas publishes
the files needed to resume and records their returned handles in Notepad. A later task
copies those retained files into its own workspace; it does not assume that an earlier task's
`work/` path exists or recreate missing work from memory. This uses the existing artifact and
copy boundaries.

The trade-off is retaining the office packages' image size while keeping conversion and explicit
local editing. This change does not claim newer OS packages, faster cold starts or identical
behavior across all websites. Disposable installed-service and built-app verification establish
only the cases recorded in `.scratch/cloud-browser-defaults/verification.md`.
