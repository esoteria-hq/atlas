// The fake engine's asked cards of one kind: every chat's cards, oldest first, each change sent as
// its event.
export class FakeAskedCards<Card extends { id: string; session_id: string }> {
  /** Every chat's cards, oldest first. */
  readonly cards: Card[] = [];

  /** `publish` sends a card as its kind's event to its chat. */
  constructor(private readonly publish: (card: Card) => void) {}

  /** A run asked for `card`, right after its step. */
  ask(card: Card): Card {
    this.cards.push(card);
    this.publish(structuredClone(card));
    return card;
  }

  /** `card`, one of these, changed: it goes out again, and a copy is what an answer carries. */
  changed(card: Card): Card {
    this.publish(structuredClone(card));
    return structuredClone(card);
  }

  find(id: string, test: (card: Card) => boolean = () => true): Card | undefined {
    return this.cards.find((card) => card.id === id && test(card));
  }

  /** One chat's cards, as its list read answers them. */
  of(sessionId: string): Card[] {
    return structuredClone(this.cards.filter((card) => card.session_id === sessionId));
  }
}
