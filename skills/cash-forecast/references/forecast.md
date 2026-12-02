# Dated cash scenarios

The standalone scripts/forecast.py helper reads a JSON object on stdin. It has no network, credentials or third-party dependencies. Run it only through Atlas's existing RunSkillHelper cloud-helper interface when numeric output is requested.

Input fields are currency (three letters), as_of and through (ISO dates, inclusive), opening_balance (decimal string in whole cents), and scenarios (one to ten names mapping to lists of date/amount objects). Positive amounts are receipts, negative amounts are payments. All inputs use the same currency; explicitly convert other currency precision before use. At most 10,000 flows per scenario are allowed. The opening balance is before the day's listed flows. Flows outside the horizon are rejected rather than silently dropped; a delayed receipt beyond the horizon is omitted explicitly from that scenario. The helper computes end-of-day balances after netting same-day flows; it cannot prove funds were available before an intraday payment. Model intraday ordering separately when that decision matters.

Output contains dated balances, each scenario's ending/minimum balance and earliest minimum date, plus ordered minimum/maximum ending balances across scenarios. Those ranges come from supplied alternatives, not calibrated confidence bands.

Worked example: an opening $100, a $150 payment tomorrow and a $20 receipt two days later gives a $50 shortfall before the receipt and ends at -$30. A scenario where the receipt arrives after the horizon ends at -$50. The resulting ending range is -$50 to -$30, regardless of negative net cash. Do not apply unsigned percentage bands that reverse the endpoints.

The helper reports arithmetic only. Verify input evidence, dates, duplications, assumptions and completeness; publishing a forecast does not authorize payments, reminders or borrowing.
