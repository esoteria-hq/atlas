# Prospect lists

The prospect lists Atlas fills, as Sales' list view reads them: `prospect_list.list` and
`prospect_list.rows`. Both read only; nothing here writes, sends or spends.

- `prospect_list.list {}` (`prospect_lists.py`, `registry_prospect_lists.py`) answers every
  list, newest first: `ProspectListView {id, name, created_at, rows, columns, waiting_card_ids}`.
  `rows` counts the kept rows (a dropped row is no longer the user's list). Each
  `ProspectColumnView {id, kind, filled, total, filling}` is one sheet column: `name`, `title`,
  `company` and `place` are `given`, `email` and `phone` are `filled`, `signal` (a row's research
  answer) is `signal`. `name` and `email` are always listed; any other column only once a kept
  row holds it, Atlas is filling it, or a card waits to fill it.
- Atlas is filling a column while a `credits.spend` card naming the list is `sending`: an Apollo
  email lookup (`apollo.emails`) fills `email`, a Clay research (`clay.research`) fills `signal`
  (`store.approvals.list_spends`). Such a card still `pending` is in `waiting_card_ids`. Atlas's
  own lookups (`FindProspectEmails`, `FindProspectPhones`) run inside a chat's tool call and leave
  no mark to read, so a column they fill is never said to be filling.
- `prospect_list.rows {list_id, offset?, limit?}` answers a page of the kept rows in list order
  (`limit` 200 by default, at most 1,000, a list's default most) and `total`, the kept rows in
  all. Each `ProspectRowView` carries the person's name, title, company, place, email and phone,
  and `signal`: `{question, answer, why, at}`, `at` the time the answer was written
  (`prospect_rows.research_at`), null for one written before that was kept. A list that doesn't
  exist is refused as invalid params.
- Neither read is a page's first read (`tests/api/test_first_read_budgets.py`): the desktop asks
  `prospect_list.list` as Sales' board draws and `prospect_list.rows` when a list is opened.
