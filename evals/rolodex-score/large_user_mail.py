"""The large user's hand-written mail: the stories its questions ask about, the noise around
them and its meetings, for make_large_user.py."""

from typing import Any

type Json = dict[str, Any]


def message(sender: str, to: list[str], days: int, text: str, cc: tuple[str, ...] = ()) -> Json:
    found: Json = {"from": sender, "to": to, "days_ago": days, "text": text}
    if cc:
        found["cc"] = list(cc)
    return found


def thread(id: str, subject: str, *messages: Json, labels: tuple[str, ...] = ()) -> Json:
    found: Json = {"id": id, "subject": subject}
    if labels:
        found["labels"] = list(labels)
    return found | {"messages": list(messages)}


def exchange(id: str, subject: str, them: str, days: int, said: str, reply: str) -> Json:
    """A thread of two: their message, and Noor's reply a day later."""
    return thread(
        id,
        subject,
        message(them, ["me"], days, said),
        message("me", [them], days - 1, reply),
    )


STORIES = [
    # The twelve questions' people, each last in touch 150 or more days ago.
    thread(
        "corvane-cert",
        "Ledgerline API certification with Corvane",
        message(
            "tomasz",
            ["me"],
            212,
            "Hi Noor,\n\nI'm Tomasz, the certification engineer at Corvane assigned to Ledgerline. "
            "I'll run your API certification end to end: the test card suite, the 3DS flows and "
            "the final sign-off. Send me your sandbox credentials when your engineers are ready "
            "and I'll book the test window.\n\nTomasz",
        ),
        message(
            "me",
            ["tomasz"],
            211,
            "Thanks Tomasz, good to have one name for this. Mateo on our side will send the "
            "sandbox credentials this week.\n\nNoor",
            cc=("mateo",),
        ),
        message(
            "tomasz",
            ["me"],
            209,
            "Received, thanks. The test window is booked; I'll send results as each suite "
            "passes.\n\nTomasz",
            cc=("mateo",),
        ),
    ),
    exchange(
        "brackenridge-quillfield",
        "Quillfield",
        "amara",
        241,
        "Noor,\n\nAfter our board prep: you mentioned wanting a way into Quillfield's finance "
        "team. I sit on a nonprofit board with Rafael Duarte, their CFO, and I'm happy to "
        "introduce you whenever you have a one-pager ready.\n\nAmara",
        "That would be great, Amara. I'll send the one-pager next week and then take you up on "
        "the introduction.\n\nNoor",
    ),
    exchange(
        "brackenridge-dinner",
        "Portfolio dinner",
        "amara",
        192,
        "Hi Noor,\n\nWe're hosting a portfolio dinner next month for founders and go-to-market "
        "leads. Would you like to join?\n\nAmara",
        "I'd love to, Amara. Count me in.\n\nNoor",
    ),
    thread(
        "tessaro-terms",
        "Ledgerline at Tessaro's partner committee",
        message(
            "ifeoma",
            ["me"],
            203,
            "Hi Noor,\n\nGreat call today. To take Ledgerline to our partner committee I need two "
            "things: how the revenue share on card interchange would work, and a customer we can "
            "speak to who runs payouts on you.\n\nIfeoma\nHead of Platform Partnerships, Tessaro",
        ),
        message(
            "me",
            ["ifeoma"],
            202,
            "Thanks Ifeoma. I'll send you our revenue share model by the end of next week, and "
            "I'll set up a reference call with one of our marketplace customers.\n\nNoor",
        ),
        message(
            "ifeoma",
            ["me"],
            200,
            "Perfect, I'll hold the committee slot for when those arrive.\n\nIfeoma",
        ),
    ),
    exchange(
        "halvard-cutoff",
        "Same-day ACH through Halvard",
        "kwame",
        302,
        "Noor,\n\nKwame here, treasury operations at Halvard Bank. Confirming the details for "
        "Ledgerline's same-day ACH through us: files must reach us by 4pm Eastern to settle the "
        "same day; anything later settles the next business day.\n\nKwame",
        "Thanks Kwame, noted. I'll pass the 4pm cutoff to our payments team.\n\nNoor",
    ),
    exchange(
        "halvard-cutoff-change",
        "Change to the same-day cutoff",
        "kwame",
        176,
        "Noor,\n\nA change from our side: from the first of next month the same-day cutoff moves "
        "earlier, to 2:30pm Eastern, because the Fed's processing window changed. Please let "
        "your payments team know.\n\nKwame",
        "Understood, thanks for the notice Kwame. I'll make sure our payouts batch runs before "
        "2:30pm Eastern.\n\nNoor",
    ),
    thread(
        "halvard-kyb",
        "Annual review of Ledgerline's KYB program",
        message(
            "beatriz",
            ["me"],
            193,
            "Hi Noor,\n\nI'm the BSA/AML officer at Halvard Bank and I'll own this year's review "
            "of Ledgerline's KYB program. I'll need your updated beneficial ownership procedures "
            "and a sample of 25 onboarded businesses.\n\nBeatriz",
        ),
        message(
            "me",
            ["beatriz"],
            192,
            "Hi Beatriz, thanks. Rosalind, our general counsel, will send the procedures, and "
            "I'll pull the sample.\n\nNoor",
            cc=("rosalind",),
        ),
        message("beatriz", ["me"], 190, "Thank you both.\n\nBeatriz", cc=("rosalind",)),
    ),
    exchange(
        "sablepoint-intro",
        "Sablepoint and Ledgerline",
        "dmitri",
        222,
        "Hi Noor,\n\nI lead business development at Sablepoint; we score fraud risk on B2B "
        "payments. Would a partnership make sense for Ledgerline?\n\nDmitri",
        "Hi Dmitri, it might. Let's talk next week.\n\nNoor",
    ),
    thread(
        "sablepoint-next",
        "Next steps after our session",
        message(
            "dmitri",
            ["me"],
            184,
            "Noor,\n\nThanks for the session. On our side I'll send over our PCI attestation of "
            "compliance and a twelve-month volume forecast so your risk team can size the "
            "integration.\n\nDmitri",
        ),
        message(
            "me",
            ["dmitri"],
            183,
            "Great, Dmitri. Once those arrive I'll get our risk team to review.\n\nNoor",
        ),
        message("dmitri", ["me"], 181, "Will do, give me a couple of weeks.\n\nDmitri"),
    ),
    exchange(
        "pellucid-kickoff",
        "Before our kickoff",
        "marisol",
        262,
        "Hi Noor,\n\nMarisol here, I run finance operations at Pellucid Commerce. Some context "
        "ahead of the kickoff: we pay out to about 3400 sellers a month across 11 countries, and "
        "our books are on NetSuite, so the reconciliation export matters most to us.\n\nMarisol",
        "Thanks Marisol, that's helpful. We'll start the kickoff with the reconciliation "
        "export.\n\nNoor",
    ),
    exchange(
        "pellucid-training",
        "AP team training done",
        "marisol",
        238,
        "Noor, our AP team finished their Ledgerline training this week. Thanks for running "
        "it.\n\nMarisol",
        "My pleasure, Marisol. Shout if anything comes up.\n\nNoor",
    ),
    exchange(
        "orbitel-hello",
        "Hello from Orbitel",
        "lucas",
        305,
        "Hi Noor,\n\nI'm Lucas, VP Partnerships at Orbitel Payments. We keep running into "
        "Ledgerline at the same customers; worth a coffee?\n\nLucas",
        "Hi Lucas, definitely. I'm free next Thursday.\n\nNoor",
    ),
    exchange(
        "orbitel-vantorra",
        "Who to talk to at Vantorra",
        "lucas",
        233,
        "Noor,\n\nSince you asked who to talk to at Vantorra: go to Mei Tanaka-Ross, their head "
        "of treasury. She chose us last year and she's looking at AP tools now. Tell her I sent "
        "you.\n\nLucas",
        "Thank you Lucas, I'll write to Mei this week and mention you.\n\nNoor",
    ),
    exchange(
        "nimbra-elif",
        "Ledgerline for Nimbra",
        "elif-old",
        318,
        "Hi Noor,\n\nI'm Elif, finance director at Nimbra Logistics. We're starting an AP "
        "automation evaluation and would like Ledgerline in it.\n\nElif",
        "Hi Elif, thanks for including us. I'll send our overview today.\n\nNoor",
    ),
    exchange(
        "elif-moved",
        "A personal update",
        "elif",
        162,
        "Noor,\n\nA personal update: I've left Nimbra and joined Halcyon Freight as head of "
        "procurement. Nimbra's AP evaluation is now with my former team. At Halcyon we're early, "
        "but let's talk once I've settled in.\n\nElif",
        "Congratulations, Elif! Thanks for letting me know. Let's talk when you're ready.\n\nNoor",
    ),
    exchange(
        "thistle-first",
        "Paying our suppliers",
        "owen",
        301,
        "Hi Noor,\n\nI'm Owen, controller at Thistle & Rowe; we're a home goods wholesaler and "
        "still pay most suppliers by check. Could we talk?\n\nOwen",
        "Hi Owen, of course. How about Wednesday?\n\nNoor",
    ),
    thread(
        "thistle-quote",
        "Virtual card pricing",
        message(
            "owen",
            ["me"],
            283,
            "Noor,\n\nThanks for the call. What would virtual cards to our suppliers cost us?\n\n"
            "Owen",
        ),
        message(
            "me",
            ["owen"],
            282,
            "Hi Owen,\n\nFor your volume we'd charge 0.9% per virtual card transaction with a "
            "$250 monthly minimum, and ACH payouts are free.\n\nNoor",
        ),
        message("owen", ["me"], 280, "Thanks Noor, I'll take it to our CFO and come back.\n\nOwen"),
    ),
    exchange(
        "larkspur-kickoff",
        "Diligence kickoff",
        "priyanka",
        271,
        "Hi Noor,\n\nI'm a principal at Larkspur Ventures and I'll run our diligence on "
        "Ledgerline's partnership channel. Looking forward to it.\n\nPriyanka",
        "Welcome, Priyanka. I'll share our partner data room today.\n\nNoor",
    ),
    exchange(
        "larkspur-churn",
        "Partner-sourced churn",
        "priyanka",
        252,
        "Noor,\n\nBefore the partner meeting I'd like to understand partner-sourced churn: what "
        "share of churned customers came through partners?\n\nPriyanka",
        "Hi Priyanka, about 8% of churned accounts came through partners, against 31% of new "
        "ones. I'll add the breakdown to the data room.\n\nNoor",
    ),
    exchange(
        "fernhollow-start",
        "Rolling out Ledgerline",
        "hana",
        291,
        "Hi Noor,\n\nHana here, COO at Fernhollow Clinics. We'll start Ledgerline AP at our 12 "
        "clinics and see how it goes.\n\nHana",
        "Wonderful, Hana. Mateo will run your onboarding.\n\nNoor",
    ),
    exchange(
        "fernhollow-expand",
        "Taking Ledgerline everywhere",
        "hana",
        166,
        "Noor,\n\nThe first clinics went well. With the Brookmere Health merger closed, we're "
        "taking Ledgerline to all 31 clinics.\n\nHana",
        "That's great news, Hana. We'll plan the rollout with your team.\n\nNoor",
    ),
    # People in touch more lately, so the index's top is full of others.
    thread(
        "corvane-launch-plan",
        "Joint launch plan",
        message(
            "sofia",
            ["me"],
            72,
            "Hi Noor,\n\nI'm Corvane's partner manager for Ledgerline. Now that the agreement is "
            "signed, let's plan the joint launch: a press note, a customer webinar and a listing "
            "in our marketplace.\n\nSofia",
        ),
        message(
            "me",
            ["sofia"],
            71,
            "Hi Sofia, sounds right. I'll draft the press note, and Mateo will handle the "
            "marketplace listing.\n\nNoor",
            cc=("mateo",),
        ),
    ),
    exchange(
        "corvane-comarketing",
        "Co-marketing budget",
        "sofia",
        30,
        "Noor, our co-marketing budget for the launch is approved: Corvane covers the webinar "
        "and half the paid ads.\n\nSofia",
        "Brilliant, thank you Sofia. We'll cover the other half.\n\nNoor",
    ),
    thread(
        "corvane-launch-week",
        "Launch week",
        message(
            "sofia",
            ["me"],
            8,
            "Launch week is set: the press note goes out first, the webinar two days later.\n\n"
            "Sofia",
        ),
        message(
            "me", ["sofia"], 6, "Perfect. Zara will speak at the webinar.\n\nNoor", cc=("zara",)
        ),
    ),
    exchange(
        "halvard-rm",
        "Your new relationship manager",
        "daniel",
        97,
        "Hi Noor,\n\nI've taken over as Ledgerline's relationship manager at Halvard Bank. I'd "
        "like a quarterly review with you and Leila.\n\nDaniel",
        "Welcome, Daniel. Leila and I will find a slot.\n\nNoor",
    ),
    thread(
        "halvard-review",
        "After the quarterly review",
        message(
            "daniel",
            ["me"],
            15,
            "Thanks for the review. Your program volume is up and we'd like to talk about raising "
            "the daily limit.\n\nDaniel",
        ),
        message(
            "me",
            ["daniel"],
            14,
            "Good news. Leila will send the numbers you asked for.\n\nNoor",
            cc=("leila",),
        ),
    ),
    exchange(
        "pellucid-renewal",
        "Two-year renewal",
        "gabriel",
        122,
        "Noor,\n\nGabriel, Pellucid's CFO. We're happy with Ledgerline and want a two-year "
        "renewal; can you send terms?\n\nGabriel",
        "Thanks Gabriel, terms to you this week.\n\nNoor",
    ),
    exchange(
        "pellucid-mexico",
        "Peso payouts",
        "gabriel",
        35,
        "We're launching in Mexico next quarter and need peso payouts. Is that on your "
        "roadmap?\n\nGabriel",
        "It is, Gabriel. Mateo can show you the beta.\n\nNoor",
    ),
    exchange(
        "brackenridge-update",
        "Partner pipeline",
        "henry",
        82,
        "Noor,\n\nHenry, operating partner at Brackenridge. The board liked your partner pipeline "
        "slide. Could you share the top ten partners by expected revenue?\n\nHenry",
        "Sure, Henry. I'll send the list tomorrow.\n\nNoor",
    ),
    exchange(
        "brackenridge-agenda",
        "Agenda for the partner update",
        "henry",
        20,
        "Agenda for our partner update attached. Zara will join too.\n\nHenry",
        "Thanks Henry, looks good.\n\nNoor",
    ),
    exchange(
        "kitewire-embed",
        "Payouts inside Kitewire",
        "yusuf",
        66,
        "Hi Noor,\n\nYusuf, VP Product at Kitewire. We'd like to embed Ledgerline's payouts in "
        "our spend app.\n\nYusuf",
        "Hi Yusuf, we'd like that too. Let's scope it.\n\nNoor",
    ),
    exchange(
        "kitewire-pilot",
        "Pilot customers",
        "yusuf",
        22,
        "Noor, we have five customers lined up for the embedded payouts pilot.\n\nYusuf",
        "Great, Yusuf. Mateo will set up their accounts.\n\nNoor",
    ),
    exchange(
        "moravia-hotels",
        "Paying our hotels",
        "chiara",
        142,
        "Hi Noor,\n\nChiara, head of finance at Moravia Travel. We pay hundreds of hotels each "
        "month and want to move them to virtual cards.\n\nChiara",
        "Hi Chiara, that's what we do best. I'll send a plan.\n\nNoor",
    ),
    exchange(
        "moravia-fx",
        "Paying in euros",
        "chiara",
        57,
        "Noor, can Ledgerline pay our Italian hotels in euros?\n\nChiara",
        "Yes, Chiara. I'll turn it on for your account.\n\nNoor",
    ),
    exchange(
        "moravia-renewal",
        "Renewal",
        "chiara",
        13,
        "Noor, we'd like to renew for another year.\n\nChiara",
        "Thank you, Chiara. Paperwork to you today.\n\nNoor",
    ),
    exchange(
        "driftwood-contract",
        "KYB checks contract",
        "rohan",
        112,
        "Hi Noor,\n\nRohan from Driftwood Labs. Here's our contract for the KYB checks we run for "
        "Ledgerline's onboarding.\n\nRohan",
        "Thanks Rohan, I'll get it signed.\n\nNoor",
    ),
    exchange(
        "driftwood-api",
        "New KYB API version",
        "rohan",
        39,
        "Noor, our new KYB API version is out; your team should move by year end.\n\nRohan",
        "Thanks Rohan, I'll tell Mateo.\n\nNoor",
    ),
    exchange(
        "aldergrove-claims",
        "Paying repair shops",
        "nadia",
        102,
        "Hi Noor,\n\nNadia, VP Finance at Aldergrove Insurance. We pay thousands of repair shops "
        "for claims and want to stop mailing checks.\n\nNadia",
        "Hi Nadia, let's talk this week.\n\nNoor",
    ),
    exchange(
        "aldergrove-security",
        "Security review",
        "nadia",
        28,
        "Noor, our security review of Ledgerline passed.\n\nNadia",
        "Great news, Nadia.\n\nNoor",
    ),
    exchange(
        "aldergrove-pilot",
        "Pilot start",
        "nadia",
        5,
        "We'd like to start the pilot with our auto claims team.\n\nNadia",
        "Wonderful. Mateo will set it up.\n\nNoor",
    ),
    exchange(
        "copperline-payouts",
        "Seller payouts",
        "sebastian",
        132,
        "Hi Noor,\n\nSebastián, head of marketplace operations at Copperline. We'd like faster "
        "seller payouts.\n\nSebastián",
        "Hi Sebastián, instant payouts are live; I'll show you.\n\nNoor",
    ),
    exchange(
        "copperline-holds",
        "Payout holds",
        "sebastian",
        50,
        "Noor, can we hold a seller's payouts while a dispute is open?\n\nSebastián",
        "Yes, there's a hold switch per seller. I'll send the guide.\n\nNoor",
    ),
    exchange(
        "tidewater-intro",
        "Tidewater and Ledgerline",
        "grace",
        88,
        "Hi Noor,\n\nGrace, head of fintech partnerships at Tidewater Trust. We'd like to be a "
        "second sponsor bank for Ledgerline.\n\nGrace",
        "Hi Grace, interesting. Let's talk.\n\nNoor",
    ),
    exchange(
        "tidewater-termsheet",
        "Term sheet",
        "grace",
        18,
        "Noor, our term sheet is attached.\n\nGrace",
        "Thanks Grace, Rosalind will review it.\n\nNoor",
    ),
    exchange(
        "board-prep",
        "Board prep",
        "zara",
        47,
        "Noor, can you take the partnerships section of the board deck?\n\nZara",
        "Yes, draft to you Friday.\n\nNoor",
    ),
    exchange(
        "partner-targets",
        "Next year's partner targets",
        "zara",
        10,
        "Let's set next year's partner-sourced revenue target together.\n\nZara",
        "Sounds good. I'll bring a proposal.\n\nNoor",
    ),
    exchange(
        "mateo-sandbox",
        "Sandbox accounts",
        "mateo",
        52,
        "Noor, I've made sandbox accounts for Kitewire and Corvane.\n\nMateo",
        "Thanks Mateo.\n\nNoor",
    ),
    exchange(
        "mateo-peso",
        "Peso payouts beta",
        "mateo",
        12,
        "The peso payouts beta is ready for Pellucid.\n\nMateo",
        "Great, I'll tell Gabriel.\n\nNoor",
    ),
    exchange(
        "rosalind-template",
        "Referral agreement template",
        "rosalind",
        68,
        "Noor, here's the new referral agreement template for partners.\n\nRosalind",
        "Thanks Rosalind, I'll use it from now on.\n\nNoor",
    ),
    exchange(
        "rosalind-dpa",
        "Data processing addendum",
        "rosalind",
        24,
        "Noor, Kitewire wants a data processing addendum before the pilot.\n\nRosalind",
        "Thanks, please send ours to Yusuf.\n\nNoor",
    ),
    exchange(
        "kenji-pipeline",
        "Partner-sourced pipeline",
        "kenji",
        40,
        "Noor, partner-sourced deals are a third of our pipeline this quarter.\n\nKenji",
        "Good to hear, Kenji.\n\nNoor",
    ),
    exchange(
        "kenji-handoffs",
        "Hand-offs from partners",
        "kenji",
        16,
        "Can partner leads come to my team within a day?\n\nKenji",
        "Yes, I'll set that up.\n\nNoor",
    ),
    exchange(
        "leila-payouts",
        "Partner payouts",
        "leila",
        58,
        "Noor, partner referral fees for last quarter are ready to pay.\n\nLeila",
        "Thanks Leila, go ahead.\n\nNoor",
    ),
    exchange(
        "leila-halvard",
        "Numbers for Halvard",
        "leila",
        13,
        "I've sent Daniel at Halvard our volume numbers.\n\nLeila",
        "Thanks Leila.\n\nNoor",
    ),
]

NOISE = [
    *(
        thread(
            f"clearing-{days}",
            "Clearing House Notes: this week in payments",
            message(
                "clearing", ["me"], days, "This week: real-time payments, card rules and more."
            ),
            labels=("CATEGORY_PROMOTIONS",),
        )
        for days in (3, 10, 17, 24, 31, 38)
    ),
    thread(
        "summit-1",
        "Early bird for Partner Payments Summit",
        message("summit", ["me"], 44, "Early bird tickets end soon."),
        labels=("CATEGORY_PROMOTIONS",),
    ),
    thread(
        "summit-2",
        "Last chance: Partner Payments Summit",
        message("summit", ["me"], 9, "Last chance to register."),
        labels=("CATEGORY_PROMOTIONS",),
    ),
    *(
        thread(
            f"tallyroll-{days}",
            "Your Tallyroll receipt",
            message("tallyroll", ["me"], days, f"Receipt: ${amount}, card ending 7720."),
            labels=("CATEGORY_UPDATES",),
        )
        for days, amount in ((4, "86.40"), (19, "212.10"), (47, "39.00"), (95, "120.75"))
    ),
    thread(
        "skyway-1",
        "Your Skyway Air itinerary",
        message("skyway", ["me"], 26, "Your flight is confirmed."),
        labels=("CATEGORY_UPDATES",),
    ),
    thread(
        "pitch-leadforge",
        "More partner leads?",
        message(
            "leadforge",
            ["me"],
            11,
            "Hi Noor, we find partner leads for fintechs. 15 minutes this week?\n\nBrandon",
        ),
    ),
    thread(
        "pitch-growthpilot",
        "SEO for Ledgerline",
        message(
            "growthpilot", ["me"], 33, "Hi Noor, your site could rank higher. Free audit?\n\nOlivia"
        ),
    ),
]

MEETINGS = [
    {
        "id": "corvane-launch",
        "title": "Corvane launch planning",
        "days_ago": 7,
        "minutes": 45,
        "with": ["sofia", "mateo"],
    },
    {
        "id": "pellucid-qbr",
        "title": "Pellucid quarterly review",
        "days_ago": 4,
        "minutes": 60,
        "with": ["gabriel", "zara"],
        "description": "Peso payouts and the two-year renewal.",
    },
    {
        "id": "brackenridge-partners",
        "title": "Brackenridge partner update",
        "days_ago": -3,
        "minutes": 30,
        "with": ["henry", "zara"],
    },
]
