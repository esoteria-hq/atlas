// What areas ask 4 (V66) asks the engine for (FIX-SPEC-AREAS 9, list 4): a list as Atlas's own
// object, its columns that Atlas fills from sources tried in order, and its signals. Typed here and
// fed nothing: the list view is drawn from this fixture only in its own test and the preview, never
// in the product, until `list.get` answers (RULINGS-AREAS S-5). Demo data only: the demo world's
// companies and `.example` addresses, never an invented person at a real company (S-30).

/** One column of a list. `given`: the user's own; `filled`: Atlas fills it; `signal`: what Atlas
 * found on a row. */
export interface ListColumn {
  id: string;
  name: string;
  kind: "given" | "filled" | "signal";
  filled: number;
  total: number;
  /** Connector ids, in the order Atlas tried them. */
  sources_tried: string[];
  /** Atlas is filling it now. */
  working: boolean;
}

/** A signal on one row: the engine's sentence and when it found it (unix seconds). */
export interface ListSignal {
  text: string;
  at: number;
}

export interface AtlasList {
  id: string;
  name: string;
  row_count: number;
  updated_at: number;
  session_id: string;
  /** Cards of this list's waiting on the user (a spend to fill a column, A-R14). */
  waiting_card_ids: string[];
  columns: ListColumn[];
  /** Cell text by row, in the columns' order; a signal column's cell is empty. */
  rows: string[][];
  /** The signal on each row, by row index; none for a row with none. */
  signals: Record<number, ListSignal>;
}

/** A connector as the list view names it: its id and name, for the sources a column tried. */
export interface ListSource {
  id: string;
  name: string;
  monogram: string;
}

const NOW = 1_794_000_000;

export const LIST_FIXTURE: AtlasList = {
  id: "list-revops",
  name: "RevOps heads, Series B",
  row_count: 40,
  updated_at: NOW - 3_600,
  session_id: "chat-revops-list",
  waiting_card_ids: ["card-fill-phones"],
  columns: [
    {
      id: "name",
      name: "Name",
      kind: "given",
      filled: 40,
      total: 40,
      sources_tried: [],
      working: false,
    },
    {
      id: "company",
      name: "Company",
      kind: "given",
      filled: 40,
      total: 40,
      sources_tried: [],
      working: false,
    },
    {
      id: "email",
      name: "Work email",
      kind: "filled",
      filled: 38,
      total: 40,
      sources_tried: ["apollo", "hunter"],
      working: false,
    },
    {
      id: "phone",
      name: "Phone",
      kind: "filled",
      filled: 12,
      total: 40,
      sources_tried: ["apollo"],
      working: true,
    },
    {
      id: "signal",
      name: "Signal",
      kind: "signal",
      filled: 2,
      total: 40,
      sources_tried: [],
      working: false,
    },
  ],
  rows: [
    ["Sarah Chen", "Wingtip", "sarah@wingtip.example", "", ""],
    ["Tom Okafor", "Globex", "tom@globex.example", "+1 415 555 0142", ""],
    ["Dana Ortiz", "Contoso", "dana@contoso.example", "", ""],
    ["Priya Shah", "Fabrikam", "", "", ""],
  ],
  signals: {
    0: { text: "Posted two RevOps roles this week", at: NOW - 86_400 },
    2: { text: "Contoso raised a Series B on Monday", at: NOW - 2 * 86_400 },
  },
};

export const LIST_SOURCES: readonly ListSource[] = [
  { id: "apollo", name: "Apollo", monogram: "Ap" },
  { id: "hunter", name: "Hunter", monogram: "Hu" },
];
