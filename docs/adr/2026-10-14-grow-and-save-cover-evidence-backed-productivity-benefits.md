# Grow and Save cover evidence-backed productivity benefits

Status: accepted; implemented as a proactive card's category. Superseded in part by `2026-10-18-grow-and-save-show-only-beside-a-figure.md`: a card shows Grow or Save only beside a figure, else Answer.

Grow and Save classify the longer-term outcome productivity work supports: Grow concerns creating or advancing revenue or earnings opportunities, Save concerns reduced spending or avoided loss, and Answer is useful work without a supported connection to such an outcome. This extends the previous new-business/customer-retention distinction because Atlas should also identify useful work from bills, spending and other connected sources. Classification requires evidence rather than a model's invented money figure.

Estimated opportunities remain distinct from verified results. A proposed saving is not money already saved, a bank balance is not the benefit of Atlas's work, and a deal's amount in play is not realized revenue. The rep accepted these categories and this evidence distinction during the design interview on October 14, 2026.

A proactive card stores this category and its reason separately from a worth's book, whose Save still means keeping a customer (`atlas/store/worth.py`); the glossary calls the card's version Card category. The current deal-derived Worth and Month line remain implementation facts, not proof of broader measured benefits. Their storage, display and aggregation changes belong to a separate later monetary-value engine; this decision does not claim that those changes are implemented.

A reply can help open or advance a potential $70,000 deal; that is a Grow connection to an outcome in play, not $70,000 earned by the reply. A supported growth opportunity can be categorized Grow before a deal is formally open or its monetary amount is known. Potential opportunity size, expected benefit and verified realized benefit must retain distinct meanings; repeating the same outcome across several cards does not establish several separate gains.

The rep clarified that the current phase performs contextual long-term classification, while estimating client/outcome value and attributable financial benefit is a separate next phase. Record the supported outcome and reasoning now; do not build a new value-estimation engine or invent an amount as part of event handling.

Scope clarification on October 17, 2026: [financial outcomes cover personal and business work](2026-10-17-financial-outcomes-cover-personal-and-business-work.md). That accepted design generalizes the categories to all work origins and personal financial outcomes; its monetary engine and realization rules remain in design.
