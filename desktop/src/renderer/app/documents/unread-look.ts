// How an unread document stands out (Akash, round 9, from six looks: raised; and no dots anywhere
// but Grow and Save): an unread one sits on a lifted card with a soft shadow; a read one lies flat
// on the page, quieter.

/** A list row: unread lifted onto a card; read rows lie flat. */
export const rowLook = (read: boolean): string => (read ? "" : "raise my-1");

/** A tile of today's: unread raised; read tiles lie flat on the page, a hairline keeping the grid. */
export const tileLook = (read: boolean): string =>
  read
    ? "border-transparent bg-transparent shadow-(--shadow-line)"
    : "border-transparent shadow-(--shadow-raise)";

/** The title: unread in full ink at weight 500, read quieter. */
export const titleLook = (read: boolean): string =>
  read ? "font-normal text-ink-2" : "font-medium text-ink";

/** An unread row's accessible name (R136, under R120): its printed title, word for word, then
 * `, unread`; a read row is its title alone, with no word for it. Never an `Unread:` prefix. */
export const unreadName = (title: string, unread: boolean): string =>
  unread ? `${title}, unread` : title;
