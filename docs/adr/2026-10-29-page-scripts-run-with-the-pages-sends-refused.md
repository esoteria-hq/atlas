# Page scripts are deferred until sends can be enforced

**Status:** replaced by `docs/adr/2026-11-02-browser-scripts-run-through-an-allow-list.md`.

The imported site guides include JavaScript snippets for reading embedded website data.
A proposed browser_script tool ran them in the signed-in page with temporary send interception.
Review found callbacks that could send after it returned, and sends through other frames or
workers that interception did not cover. Closing its page does not enforce that wider boundary.

Atlas therefore exposes no arbitrary page-script tool or HTTP route. Imported snippets remain
marked unavailable, with normal guarded page reads as the fallback. Page scripts can return only
after their execution cannot bypass website approval cards. The rest of the skill import ships
independently.
