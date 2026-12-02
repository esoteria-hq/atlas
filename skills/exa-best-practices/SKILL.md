---
name: exa-best-practices
description: Reference guide for Exa search tools. Covers tool selection, citation standards, search optimization, and troubleshooting. Also useful as background context for improving search quality.
---

# Exa Best Practices

## Tool Selection

| Need | Tool | When |
|------|------|------|
| Web search | `search` (through `RunAppAction`) | Current info, news, research, general questions, code examples |
| Read a URL | `get_contents` (through `RunAppAction`) | Extract content from a known URL |

## Citation Standards

When using Exa search results, always cite sources:

- **Inline citations**: Every fact or claim should reference its source
- **Source URLs**: Include the actual URL, not just the title
- **Sources section**: End responses with a list of all sources used
- **Never fabricate URLs**: Only cite URLs that appear in search results

## Search Quality Tips

1. **Natural language queries** work better than keyword stuffing
2. **Be specific** — include dates, names, versions when relevant
3. **Multiple queries** with different phrasings improve coverage
4. **Adjust result count** to match the depth needed (3-5 quick, 10-20 deep)

## Getting Started

1. Get your API key at https://dashboard.exa.ai/api-keys
2. Connect Exa with the Connect card (AskToConnect)
3. Start searching with the `exa-web-search` or `exa-fetch` skill

## Troubleshooting

- **Tools not available**: Check if Exa is connected. If `SearchAppActions` for `app: exa` returns no `search` or `get_contents`, stop and request the user to connect Exa with the Connect card (AskToConnect).
- **No results**: Try rephrasing the query or broadening search terms
