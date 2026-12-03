# 10: Grok's errands, scheduling and send-on-behalf

**What to build:** Grok's 12 errands (accommodation-booking, flight-booking, food-ordering, grocery-shopping, job-search, orders-and-returns, purchases, restaurant-booking, restaurant-recommendations, rideshare, shopping, subscription-management) plus scheduling and send-on-behalf (whole; Atlas's code still puts every send on a card until Auto Review ships). Payment steps map to `finance_buy`/Link; vault, Shop Pay, X Money and phone-call steps are marked.

**Blocked by:** 08

**Status:** done

- [ ] All 14 pass the import checks
- [ ] Missing-capability markers name vault, Shop Pay, X Money, phone calls and card fields where used
- [ ] A real run loads `purchases` and `scheduling`
