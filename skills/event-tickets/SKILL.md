---
name: event-tickets
description: "When the user wants tickets to a concert, game, show or other event, asks which seats are best or what they really cost with fees, or wants to transfer or resell tickets they already have, read this before you search any ticket site or touch a checkout."
---

# Event Tickets

## Find the right event and seats

- Pin down the exact event and the number of tickets before searching seats. A request for three options does not mean three seats.

- Read [ticket search and checkout](references/tickets.md) before searching. It covers sources, comparing seats and the review.

- Compare exact seats by their delivered total for the whole party, with primary and resale offers side by side. Verify any feature that decides the choice, such as the view, accessible seating or cover from weather.

## Buy and confirm

- A search result or purchase link does not buy anything. Have a computerUse Subagent fill the seller's checkout up to payment.

- Follow the `shopping` skill's checkout for the final refresh, worse terms, approval and an uncertain result: pay with `RequestCardPurchase`, whose purchase card waits for the user's Pay, or hand payment to the user with Take over (`RequestTakeOver`). A click that pays, buys or places the order waits on its card in the chat, the floor for money: tell the user it's there. With RequestCardPurchase, Atlas presses pay itself once the user approves its purchase card, so make no place-order click after it, and read the confirmation page once the card is decided. RequestCardPurchase pays with the Ramp Agent Card when Ramp is connected, so for a personal purchase pass the user's Link card in pay_with; Ramp stays for work purchases.

## Transfer or resell tickets

- Buy only the quantity the user needs, within the event's purchase limits. Never stockpile tickets or work around limits to create resale stock.

- For tickets the user already owns, check whether the issuer allows transfer or resale, and whether identity checks, local law or price caps apply. Some countries cap resale at face value or require named tickets.

- Compare the net proceeds after fees and the buyer's delivery deadline. Prefer the event's official exchange or supported transfer when it suits.

- Verify the exact tickets and recipient before an authorized transfer or listing. A listing is not a sale and a sale is not a completed transfer, so keep the confirmation for each step.

## Available connectors

- Ticketmaster (missing) for event search, live seat picks with prices, and checkout links for Ticketmaster events.

- Link by Stripe (the `using-link` skill), through `RequestCardPurchase`, for paying a website checkout with a one-time card.

- Use `SearchAppActions` for other connected apps' operations, `AskToConnect` for apps the user could connect, and `Skill` to find related skills.

- If nothing here fits, search the apps Atlas can connect with `AskToConnect` and offer one; a hosted MCP server the user finds, they add on the Connectors page under Custom MCP connections (the `using-custom-mcp` skill).

## Websites

- Use a computerUse Subagent through Task for seat selection and checkout with the official seller, found through the venue, team, artist or promoter page. Carry the event, date, quantity and seat requirements, and ask for the exact seats and delivered total.

- Use the Ticketmaster site for transferring or reselling tickets in the user's account: the user signs in with Take over (`RequestTakeOver`).

- [AXS](https://www.axs.com/) is the primary seller for many venues. [SeatGeek](https://seatgeek.com/), [StubHub](https://www.stubhub.com/) and [Vivid Seats](https://www.vividseats.com/) add resale in the US, and [Viagogo](https://www.viagogo.com/) internationally.

- In the UK and Europe, check [See Tickets](https://www.seetickets.com/), [Dice](https://dice.fm/) and [Eventim](https://www.eventim.de/) in Germany, with [Twickets](https://www.twickets.live/) and [TicketSwap](https://www.ticketswap.com/) for fan resale with price limits.

- In Japan, use the official route through [eplus](https://eplus.jp/) or [Ticket Pia](https://t.pia.jp/). Tickets are often tied to the buyer's name or a Japanese phone number, so check visitor eligibility before recommending an offer.

## Alternatives for better results

- Check the box office and official presales, such as fan clubs, card offers and venue newsletters, before turning to resale.

- Compare a nearby section, another permitted date or the official exchange when it could offer better value. Resale prices can move close to the event, so weigh waiting against the risk of selling out.

- Prefer a seller with a buyer guarantee and delivery well before the event when paying resale prices.
