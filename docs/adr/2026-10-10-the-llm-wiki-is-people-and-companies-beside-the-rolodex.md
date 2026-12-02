# The LLM wiki is people and companies, beside the Rolodex, never written into it

The LLM wiki has a page only for a person or a company (an investor, a fund and a university
count), and only when a document says who they are or whom they're linked to. There are no
pages for topics or files: Old Atlas's wiki had them, and 3,716 of one rep's 4,271 pages
described files while 9 were people. Its purpose is the people the rep's documents know and the
rep has never written to, and the routes to them.

The Rolodex keeps the people, companies and deals in the rep's mail, calendar and CRM. Neither
writes into the other. A wiki page for someone also in the Rolodex (the same email, or the same
full name at the same company) carries that record's id and only what documents say; a read shows
both, each labelled. Old Atlas bridged its wiki and its CRM both ways and they rewrote each other
hourly (115 of 249 of one rep's timeline rows were bridge notes). So an amount in a proposal stays
on the wiki page and never becomes the Rolodex's deal amount.

Pages are rows in the profile's database (pages, their lines, their links, the files they came
from), each read as one markdown page, and Atlas reaches them through its own tools, not Hermes's
`llm-wiki` skill over plain files as Karpathy, Hermes and Old Atlas keep them. Every line names
the file it came from, so a changed file's lines are replaced and a deleted file's are marked;
the background reading and every run both write; routes two people deep are a query; and Old Atlas's bugs
(a second write wiping a page, one person under two names, an index out of date) were all fixed
in code, which rows and tools enforce rather than a skill the model must remember.

The document-only source boundary is amended by `2026-10-19-atlas-may-save-useful-evidence-while-working.md`: useful evidence from email, meetings, and research may also feed the Wiki with its original source and date. The existing Mac document reading and no-mirroring behavior remain; this does not create a bidirectional copy between Wiki and Rolodex.

Superseded by `2026-10-23-the-rolodex-is-an-llm-wiki-of-markdown-pages.md`: the LLM wiki and the Rolodex are one folder of pages the model writes.
