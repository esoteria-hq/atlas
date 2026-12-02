// What a seat costs on each plan, in dollars a month.
export const SEAT_PRICE: Record<string, number> = {
  team: 32,
  enterprise: 40,
};

export const quote = (plan: string, seats: number) => (SEAT_PRICE[plan] ?? 0) * seats;
