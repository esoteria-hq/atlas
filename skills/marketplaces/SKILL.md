---
name: marketplaces
description: "When the user wants to buy or sell something used, asks what an item is worth secondhand, or mentions eBay, Facebook Marketplace or Craigslist, read this before you price, search, list or message anyone. Tickets are event-tickets; a new item from a store is shopping."
---

# Marketplaces

## Value the item and choose a market

- Establish whether the user wants to buy, sell or value an item, and keep its exact model, condition, included parts, location, budget and whether it will be shipped or collected.

- Value an item from recent sold listings, not asking prices, and compare it with the new price and refurbished offers. Use the `shopping` skill when a new item or a retailer offer might suit the user better.

- Choose the market where the item will change hands. Local marketplaces suit bulky items and cash-on-collection, while a marketplace with checkout and buyer protection suits small or valuable items that ship.

- Use the `event-tickets` skill for tickets, because transfer rules and admission guarantees differ from ordinary goods.

## Buy safely

- Check that the photos, title and description agree, read the seller's history and ratings, and ask about anything missing before committing. A price far below similar listings is a warning sign.

- Inspect the item before paying. Test electronics, check that a phone is not locked or reported lost, and for a vehicle check its history report and paperwork.

- Pay through the marketplace's checkout or another method with buyer protection where one is offered. Avoid wire transfers, gift cards, crypto and instant bank transfers to strangers, and never send a deposit to hold an item nobody has seen.

- In a checkout, pay with `RequestCardPurchase`, whose purchase card waits for the user's Pay, or hand payment to the user with Take over (`RequestTakeOver`); never type card details. A click that pays, buys or places the order waits on its card in the chat, the floor for money: tell the user it's there. With RequestCardPurchase, Atlas presses pay itself once the user approves its purchase card, so make no place-order click after it, and read the confirmation page once the card is decided. RequestCardPurchase pays with the Ramp Agent Card when Ramp is connected, so for a personal purchase pass the user's Link card in pay_with; Ramp stays for work purchases.

- Stop and check the facts when someone asks to move off the platform, to pay a different person or to accept a changed description.

- Never share a verification code that a buyer or seller sends or asks for, because it can hand over the user's account.

## Sell safely

- Use the user's own photos and describe the condition, defects and included parts accurately. Keep the home address out of a public listing and give a general area instead.

- Price from sold listings and show the platform's fees and the likely net proceeds before proposing a price.

- Hand the item over only after payment has cleared. Treat overpayments, refund requests, payment screenshots and emails claiming a payment as signs of a scam, and ship only with tracking to the address in the platform's order.

- Keep a draft separate from a published listing and an enquiry separate from a binding offer. Some sites publish as soon as every field is filled, so get the user's yes on the exact listing before you fill the last field.

## Meet and complete the handover

- Suggest a busy, well-lit public place in daylight, such as a police station's safe-exchange spot, and let the user bring someone along. Keep to the times and places the user approves.

- Get the user's approval for each message that commits them to a price, a hold, a meetup or a payment arrangement. Use the `messaging` skill for the conversation itself.

- Do not report payment, dispatch or collection until the marketplace or payment record confirms it. After an uncertain offer, payment or publication, check its status before trying again.

## Available connectors

- Facebook (missing) for Marketplace search, listing details, seller ratings and the user's own listings.

- Messenger (missing) for contacting a Marketplace seller and continuing that conversation.

- Facebook Marketplace is reachable on its site once the user signs in with Take over (`RequestTakeOver`).

- Use `SearchAppActions` for other connected apps' operations, `AskToConnect` for apps the user could connect, and `Skill` to find related skills.

- If nothing here fits, search the apps Atlas can connect with `AskToConnect` and offer one; a hosted MCP server the user finds, they add on the Connectors page under Custom MCP connections (the `using-custom-mcp` skill).

## Websites

- Search and transact on these sites with a computerUse Subagent through Task, giving the exact item, condition, price range and the city or postcode where it will change hands. Have the task return each listing's price, condition, location, seller rating and payment or shipping terms. Sign-ins go to the user with Take over (the `sign-in` skill).

- [eBay](https://www.ebay.com/) for new and used goods that ship, sold-listing prices and its Money Back Guarantee.

- [Craigslist](https://www.craigslist.org/) for local listings in North American cities, without built-in payment protection, and [Kijiji](https://www.kijiji.ca/) in Canada.

- [Gumtree](https://www.gumtree.com/) in the UK and [Gumtree Australia](https://www.gumtree.com.au/) for local listings.

- [Leboncoin](https://www.leboncoin.fr/) in France, [Kleinanzeigen](https://www.kleinanzeigen.de/) in Germany, [Mercari Japan](https://jp.mercari.com/) in Japan and [Mercado Libre](https://www.mercadolibre.com.mx/) in Mexico and Latin America. Check each site's account, payment and delivery requirements rather than assuming cross-border access.

## Alternatives for better results

- Compare a specialist resale site, a trade-in offer or a local dealer when authentication, warranty or convenience matter more than the last bit of price.

- Watch for a better listing when the user can wait, instead of settling for a weak match.
