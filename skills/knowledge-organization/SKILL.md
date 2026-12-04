---
name: knowledge-organization
description: "When the user mentions their notes, a notebook, a Notion page, Apple Notes, Obsidian or a Google Doc they keep notes in, or asks you to find, add to or tidy them, read this before you answer or create a new note. Tasks and to-dos are task-management."
---

# Notes

## Find the user's notes first

- When the user mentions a notebook, note or document, look where they keep notes before answering or creating anything. That may be Notion, Evernote, a Google Doc, a file in Google Drive, Dropbox or Box, or a local note. On the user's Mac, look in Apple Notes (`MacReadNotes` (action search)), an Obsidian vault (`SearchObsidian`) and their files (`SearchComputerFiles`). Ask one short question when several places are plausible.

- Search by title and likely words, then try variants and other locations if the first search misses. Local files say nothing about what a connected account holds.

- If the note still cannot be found, say where you looked before offering to create one.

## Add to existing notes

- Read the current note before changing it, and follow its structure, such as dated entries, headings or a running list.

- Add to the record the user named. A new local file does not fulfill a request to update an existing notebook.

- Keep IDs, links and sharing intact where the app allows, and avoid creating a second copy of the same note.

## Write a note worth keeping

- Give it a clear title, the date, a short summary and links to its sources. Keep quoted text apart from the user's own words, and put action items where the user tracks tasks, as the `task-management` skill describes.

## Organize a collection

- Organize around how the notes will be used, such as by project, topic or decision. Keep current guidance apart from history and unresolved ideas.

- Look at a few representative notes before reorganizing, and keep a structure that already works for the user. Show the proposed structure first for a large change.

- Keep moving, copying, trashing and permanent deletion distinct. Atlas never trashes or deletes files in Google or Microsoft accounts; the user does that. After an interrupted change, check what was saved before repeating it, then verify the main links and share them.

## Available connectors

- Notion (the `using-notion` skill) for pages in the user's Notion workspace and reading its databases.

Atlas can't do this step yet: Notion database rows and properties
- Add a row to a Notion database or set its properties.

- Apple Notes (`MacReadNotes` (action search), `MacReadNotes` (action read), `MacWriteNotes` (action create), `MacWriteNotes` (action append)) on the user's Mac.

- OneNote (the `using-microsoft` skill, through `SearchMicrosoftMethods`) for notebooks in a Microsoft account.

- Confluence (the `using-atlassian` skill) for a team's wiki pages.

- Google Docs (the `using-google` skill) for reading and editing notes kept as Google documents.

- Google Drive (the `using-google` skill) for finding notebooks and documents saved in Drive.

- Evernote (the `using-evernote` skill (missing)) for searching notebooks and for adding, editing, moving, tagging, trashing and restoring notes.

- Dropbox (the `using-dropbox` skill) for notes and documents stored as files in Dropbox.

- Box (the `using-box` skill (missing)) for notes and documents in a Box workspace.

- Use `GetDynamicTools` to find other connectors and `Skill` to find related skills.

- If nothing here fits, offer an app on the Connectors page with `AskToConnect`; a hosted MCP server the user finds, they add on the Connectors page under Custom MCP connections (the `using-custom-mcp` skill).

### When available

- These connectors depend on the user's channel or devices. `GetDynamicTools` shows which ones this session has.

- Readwise (the `using-hosted-mcp-productivity` skill) for the user's reading highlights and saved articles.

- Studocu (the `using-studocu` skill (missing)) for study materials, courses and study projects.

## Websites

- Use a computerUse Subagent through Task for a notes app without a connector, signed in to the user's account. Tell it which notebook and page to open and what to add or find, and have it confirm the saved text.

- [Google Keep](https://keep.google.com/) for quick notes and lists in a Google account.

- [iCloud Notes](https://www.icloud.com/notes/) for Apple Notes only when the user's Mac isn't available.

- [Evernote](https://www.evernote.com/) for notes in Evernote. Get the user's yes first before sharing notes, deleting notebooks or deleting notes permanently.

## Alternatives for better results

- A linked index note, or a few consistent titles and tags, often fixes retrieval without a large migration.

- An export can be enough for analysis without moving the originals.

- Ask how the user expects to find a note later when choosing between folders, tags and titles.
