# The app never shows the LLM wiki, skills or Projects

The LLM wiki, Atlas's skills and Projects are how Atlas works, not things the rep works with. The
rep asks for an outcome; which document pages, instructions or shared file folders Atlas uses
to get there is Atlas's business. So the desktop app has no page, card or control for any of
them: no LLM wiki or Skills in the rail or ⌘K, no "In the LLM wiki" card on a person or a
company, and no Projects box above a chat or in the routine form.

The engine keeps all three as they are: the LLM wiki still reads the rep's Mac documents and
Atlas still uses it for routes and introductions, skills still load through the tool registry
(`docs/adr/2026-10-11-skills-load-through-the-tool-registry.md`), and a routine edited in the app
keeps the Projects it already had. This reverses the LLM wiki's page under Records and the Skills
page in the rail's foot. Their wire methods stay in the contract for the engine's own use.

The LLM wiki part is superseded by `2026-10-23-the-rolodex-is-an-llm-wiki-of-markdown-pages.md`: the Rolodex is pages and the app shows them.
