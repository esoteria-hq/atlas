"""The large user's hand-written mail for its deal and topic questions: a deal's story over
several messages, and work that spans several people's threads, each person last in touch 150 or
more days ago, for make_large_user.py."""

from large_user_mail import Json, exchange, message, thread

DEALS_AND_TOPICS: list[Json] = [
    thread(
        "tessaro-committee",
        "Revenue share and the reference call",
        message(
            "me",
            ["ifeoma"],
            178,
            "Hi Ifeoma,\n\nAs promised, our revenue share model: Tessaro keeps 25% of the card "
            "interchange on every payout from a customer you refer, rising to 35% once referred "
            "volume passes $10 million a month. For the reference call, Marisol Fuentes at "
            "Pellucid Commerce has agreed to speak with you.\n\nNoor",
        ),
        message(
            "ifeoma",
            ["me"],
            165,
            "Noor,\n\nThe partner committee met. They like the revenue share, and the call with "
            "Marisol went well. One condition before they approve: twelve months of exclusivity, "
            "so Ledgerline takes on no other platform partner like us in the UK.\n\nIfeoma",
        ),
        message(
            "me",
            ["ifeoma"],
            164,
            "Thanks Ifeoma. We can't agree to exclusivity: two UK platforms are already in our "
            "pipeline. What I can offer is a 90-day head start: Tessaro launches first, and we "
            "announce no other UK platform partner for 90 days.\n\nNoor",
        ),
        message(
            "ifeoma",
            ["me"],
            158,
            "I took the 90-day head start back to the committee. They'll decide at their next "
            "quarterly meeting, so this waits until then.\n\nIfeoma",
        ),
    ),
    thread(
        "fernhollow-pricing",
        "Pricing for all 31 clinics",
        message(
            "hana",
            ["me"],
            164,
            "Noor,\n\nOne thing before we go to all 31 clinics: we pay 40 cents a payment today, "
            "and at nearly three times the volume our finance committee expects a better rate. "
            "Also, the Brookmere clinics use a different bank, so we'll need a second funding "
            "account.\n\nHana",
        ),
        message(
            "me",
            ["hana"],
            163,
            "Hi Hana,\n\nFor the 31-clinic rollout: 30 cents a payment on a two-year term, and the "
            "second funding account at no charge.\n\nNoor",
        ),
        message(
            "hana",
            ["me"],
            157,
            "Agreed on 30 cents and the second funding account. Our finance committee signs off "
            "anything for two years, and it meets next month; I'll send the signed order form "
            "after that.\n\nHana",
        ),
        message(
            "me",
            ["hana"],
            156,
            "Thanks Hana. I'll have the order form ready for the committee.\n\nNoor",
        ),
    ),
    exchange(
        "larkspur-references",
        "Speaking to your partners",
        "priyanka",
        250,
        "Noor,\n\nFor our partner meeting I'd like to speak to two of your partners directly: one "
        "bank and one platform. Can you set that up?\n\nPriyanka",
        "Of course, Priyanka. I'll ask Halvard Bank and Orbitel Payments and come back to you "
        "with names.\n\nNoor",
    ),
    thread(
        "orbitel-reference",
        "A call with Larkspur?",
        message(
            "me",
            ["lucas"],
            248,
            "Hi Lucas,\n\nLarkspur Ventures is doing diligence on our partner channel. Would you "
            "take a 20-minute call with Priyanka Venkataraman, a principal there?\n\nNoor",
        ),
        message(
            "lucas",
            ["me"],
            246,
            "Happy to, Noor. I'll tell her about the customers we share. Send her my way.\n\nLucas",
        ),
    ),
    thread(
        "halvard-reference",
        "A call with Larkspur?",
        message(
            "me",
            ["kwame"],
            248,
            "Hi Kwame,\n\nLarkspur Ventures is doing diligence on our partner channel. Would you "
            "take a short call with Priyanka Venkataraman, a principal there?\n\nNoor",
        ),
        message(
            "kwame",
            ["me"],
            245,
            "Noor, I'd like to, but bank policy doesn't let me act as a reference for a client. "
            "Our relationship team can send a letter confirming your program is in good standing "
            "instead.\n\nKwame",
        ),
        message(
            "me",
            ["kwame"],
            244,
            "Understood, Kwame. A letter would be great, thank you.\n\nNoor",
        ),
    ),
    thread(
        "halvard-kyb-findings",
        "KYB review: findings",
        message(
            "beatriz",
            ["me"],
            172,
            "Noor,\n\nThe review is done. Your procedures are fine, but 3 of the 25 sampled "
            "businesses are missing beneficial ownership documents. Please fix those three within "
            "60 days and tell me how you'll stop it happening again.\n\nBeatriz",
            cc=("rosalind",),
        ),
        message(
            "me",
            ["beatriz"],
            171,
            "Thanks Beatriz. Driftwood Labs runs our KYB checks; I'll have them re-run the three, "
            "and Rosalind will send you our change to the onboarding checklist.\n\nNoor",
            cc=("rosalind",),
        ),
    ),
    thread(
        "driftwood-rerun",
        "Three KYB re-runs for Halvard",
        message(
            "me",
            ["rohan"],
            171,
            "Hi Rohan,\n\nHalvard's KYB review found 3 businesses missing beneficial ownership "
            "documents. Could Driftwood re-run the checks on those three this week? Mateo has the "
            "list.\n\nNoor",
        ),
        message(
            "rohan",
            ["me"],
            168,
            "Done, Noor. Two now pass with the documents collected. The third business has been "
            "dissolved, so you'll want to offboard it.\n\nRohan",
        ),
        message(
            "me",
            ["rohan"],
            167,
            "Thanks Rohan. I'll tell Beatriz and have Mateo close the account.\n\nNoor",
        ),
    ),
]
