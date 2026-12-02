# Chrome runs browser-use's default extensions

browser-use runs Chrome with three extensions by default (`BrowserProfile.enable_default_extensions`):
uBlock Origin Lite, I still don't care about cookies, and a tab helper. The cloud computer launched
its own Chrome without any, so pages came with their ads, trackers and consent banners. Measured on
the local cloud computer (2026-10-21, same pages, extensions off then on): forbes.com 20 frames and
5.7 s to load, then 6 frames and 1.2 s; bbc.com 8 frames and 4.8 s, then 2 and 1.9 s; the Guardian's
two consent banners gone. Ad frames are what slowed the frame privacy check and made it give up
(Amazon), what the CAPTCHA check mistook for a challenge (BBC), and what kept idle tabs busy.

The machine's setup fetches uBlock Origin Lite and I still don't care about cookies from Google's
update service, as browser-use does, into `/opt/cloud-computer/extensions`, and the service's Chrome
loads them (Google Chrome needs its `DisableLoadExtensionCommandLineSwitch` feature off for that).
The folder belongs to Chrome's user: Chrome writes each extension's indexed rules there the first
time a profile loads it, every task has a new profile, and a read-only folder fails to load. That
user already owns every profile, so this grants a page nothing it couldn't reach before. A fetch
that fails leaves Chrome without that extension, never without Chrome. The tab helper is left out:
Atlas manages its own tabs.

Neither extension reads or sends page content anywhere; both are Manifest V3 rule sets. A site the
cookie handler breaks is a reason to add it to browser-use's whitelist mechanism, not to remove it.
