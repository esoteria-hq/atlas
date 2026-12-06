// How an unread document stands out: lifted onto a card, while a read one lies flat.

export const rowLook = (read: boolean): string => (read ? "" : "raise my-1");

export const tileLook = (read: boolean): string =>
  read
    ? "border-transparent bg-transparent shadow-(--shadow-line)"
    : "border-transparent shadow-(--shadow-raise)";

export const titleLook = (read: boolean): string =>
  read ? "font-normal text-ink-2" : "font-medium text-ink";

export const unreadName = (title: string, unread: boolean): string =>
  unread ? `${title}, unread` : title;
