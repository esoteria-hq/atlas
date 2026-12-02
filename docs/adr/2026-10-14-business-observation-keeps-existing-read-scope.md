# Business observation keeps existing read scope

Business sources use bounded current reads through existing connections while native push setup
is unavailable. CRM object cursors remain independent of Rolodex acknowledgements; Notion/Figma
require exact verified resource selections, and GitHub preserves its existing repository picker.
This provides durable direct Atlas observations without introducing a second authorization model,
at the cost of explicit polling delay and incomplete history/deletion coverage. Current selection
revisions fence queued work, while future signed push can reuse the same observations and readers.
