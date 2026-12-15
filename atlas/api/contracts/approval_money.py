"""Approval cards that spend the user's money or credits or start sending: credits spent on a
prospect list, an app's paid action or launch, a campaign's send, a money app's change and a
purchase, each with what it did."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

# What a spend's count counts: people on a list, or the companies they work at.
type SpendUnit = Literal["people", "companies"]
# What an instantly.send card does: start an Atlas campaign sending, or add people to one that is.
type CampaignSendAction = Literal["launch", "add_people"]
# Who pays for a purchase card: Ramp Agent Card, Link, a saved Vault card, or Shop Pay.
type PurchaseProvider = Literal["link", "ramp", "vault_card", "shop_pay"]


class PurchaseWalletOption(BaseModel):
    """One selectable funding source shown on a purchase approval card."""

    model_config = ConfigDict(extra="forbid")

    id: str
    label: str
    provider: PurchaseProvider
    brand: str
    last4: str
    hint: str = ""
    selected: bool = False


class ActionArgument(BaseModel):
    """One argument an app action runs on, as its cost card shows it."""

    model_config = ConfigDict(extra="forbid")

    name: str = Field(description="As the app's action names it, such as full_name.")
    value: str = Field(description="Words as given; anything else as its JSON.")


class SpendOutcome(BaseModel):
    """What a spend did, so far as it got."""

    model_config = ConfigDict(extra="forbid")

    said: str = Field(
        description='In words, such as "Looked up 25 people: found 18 emails, 18 credits spent."'
    )
    credits_spent: float | None = Field(
        description=(
            "The credits it spent, as the app reported them or as the balance dropped; "
            "null when neither says."
        )
    )
    balance: float | None = Field(
        description="The user's balance afterwards; null when the app didn't say."
    )


class CreditSpend(BaseModel):
    """Spending the user's credits in an app on a prospect list; nothing is spent before its
    Spend credits."""

    model_config = ConfigDict(extra="forbid")

    app: str = Field(description="The app whose credits it spends, such as Apollo.")
    action: str = Field(description='What it does, in words, such as "Get work emails".')
    prospect_list: str = Field(description="The prospect list's name.")
    count: int = Field(
        description=(
            "How many it covers (the first that many still to do on the list), which Edit "
            "changes, and the most it may cover."
        )
    )
    most: int
    unit: SpendUnit
    credits_each: float = Field(description="The estimate: credits_each for each one counted.")
    estimated_credits: float
    balance: float | None = Field(
        description=(
            "The user's credits left when Atlas proposed it; null when the app wouldn't say."
        )
    )
    left_out: int = Field(
        description=(
            "People on the list the user left out, dropped from it before anything is spent."
        )
    )
    warnings: list[str] = Field(
        description=(
            "What the user should know before approving, such as an estimate over the balance."
        )
    )
    outcome: SpendOutcome | None = Field(
        description="What it did, once done (or stopped); null before."
    )


class AppActionOutcome(BaseModel):
    """What an app action did once the user's yes ran it, so far as Atlas can tell."""

    model_config = ConfigDict(extra="forbid")

    said: str = Field(
        description='In words, such as "Ran Email-Finder in Hunter: about 1 credit spent.".'
    )
    answer: str | None = Field(
        description=(
            "What the app answered, as words or JSON: its start when long (the whole "
            "saved for Atlas to read, as `said` says); null when it answered nothing "
            "(refused or cut off)."
        )
    )
    credits_spent: float | None = Field(
        description=(
            "The credits it spent, as the balance dropped; null when the app doesn't say "
            "its balance."
        )
    )
    balance: float | None = Field(
        description="The user's balance afterwards; null when the app didn't say."
    )


class AppActionSpend(BaseModel):
    """An app action that spends the user's credits, exactly as its yes runs it, once.

    Nothing is spent before the user's yes, and it can't be edited."""

    model_config = ConfigDict(extra="forbid")

    app: str = Field(
        description=(
            "The app, such as Hunter, and its action, as the app names it, such as Email-Finder."
        )
    )
    action: str
    runs_on: list[ActionArgument] = Field(
        description="What it runs on: each argument it is called with, in order."
    )
    estimated_credits: float | None = Field(
        description="The estimate; null when Atlas has no figure for the action (unknown)."
    )
    up_to: bool = Field(
        description=(
            "The app charges only when it finds something, so the estimate is the most it spends."
        )
    )
    balance: float | None = Field(
        description=(
            "The user's credits left when Atlas proposed it; null when the app wouldn't say."
        )
    )
    warnings: list[str] = Field(
        description=(
            "What the user should know before approving, such as an estimate Atlas can't make."
        )
    )
    outcome: AppActionOutcome | None = Field(
        description="What it did, once done (or stopped); null before."
    )


class AppLaunchOutcome(BaseModel):
    """What a launch in an app did once Launch ran it, so far as Atlas can tell."""

    model_config = ConfigDict(extra="forbid")

    said: str = Field(description='In words, such as "Ran Start-Sequence in Hunter.".')
    answer: str | None = Field(
        description=(
            "What the app answered, as words or JSON: its start when long (the whole "
            "saved for Atlas to read, as `said` says); null when it answered nothing "
            "(refused or cut off)."
        )
    )


class AppLaunch(BaseModel):
    """Starting a campaign or sequence in an app of the apps table, or adding people to one that
    is sending, exactly as Launch runs it, once: its people get emails at once.

    Nothing is sent before Launch, and it can't be edited."""

    model_config = ConfigDict(extra="forbid")

    app: str = Field(
        description=(
            "The app, such as Hunter, and its action, as the app names it, such as Start-Sequence."
        )
    )
    action: str
    called: str = Field(description="What the app calls what it launches, such as sequence.")
    campaign: str | None = Field(
        description=(
            "The campaign or sequence the call names (its id in the app); null when it names none."
        )
    )
    people: int | None = Field(
        description=(
            "How many people it adds; null when it adds nobody (a start sends to everyone in it)."
        )
    )
    runs_on: list[ActionArgument] = Field(description="Each argument it is called with, in order.")
    outcome: AppLaunchOutcome | None = Field(
        description="What it did, once done (or stopped); null before."
    )


class EmailVariant(BaseModel):
    """One version of an email of a campaign's sequence; Instantly sends each person one of them."""

    model_config = ConfigDict(extra="forbid")

    subject: str = Field(description="Empty on a follow-up sent in the same thread.")
    text: str = Field(description="Its words as plain text.")


class SequenceEmail(BaseModel):
    """One email of a campaign's sequence, as Instantly holds it: every version of it."""

    model_config = ConfigDict(extra="forbid")

    variants: list[EmailVariant]
    then_wait_days: float = Field(
        description="Days Instantly waits after it before the next email."
    )


class CampaignSend(BaseModel):
    """An Atlas campaign in Instantly starting to send (`launch`), or people added to one that is
    sending (`add_people`), who get its emails at once; nothing changes before Launch."""

    model_config = ConfigDict(extra="forbid")

    action: CampaignSendAction
    workspace: str = Field(description="The Instantly workspace and the campaign's name.")
    campaign: str
    status: str = Field(
        description=(
            'Instantly\'s status for it when Atlas proposed it, in words ("draft", '
            '"paused", "active").'
        )
    )
    people: int = Field(
        description=(
            "How many people get its emails: everyone in it (launch) or those added (add_people)."
        )
    )
    adding: list[str] = Field(
        description="The emails of the people added (add_people); empty on launch."
    )
    left_out: list[str] = Field(
        description=(
            "People the user left out: kept out of those added (add_people), or in the "
            "campaign, so Launch sends nothing until they're removed from it in Instantly "
            "(launch)."
        )
    )
    emails: list[SequenceEmail]
    cc: list[str] = Field(description="Who every email is copied to.")
    bcc: list[str]
    sending_accounts: list[str]
    schedule: list[str] = Field(
        description=(
            'When it sends, one line a schedule ("Mon,Tue,Wed,Thu,Fri 09:00-17:00 '
            'Europe/Berlin"), then the day it starts and ends when set ("From '
            '2026-12-01", "Until 2027-01-31").'
        )
    )
    daily_limit: int | None = Field(
        description="The most emails it sends a day; null when Instantly didn't say."
    )
    stop_on_reply: bool
    outcome: str | None = Field(
        description=(
            'Once done, what Instantly says now, such as "Sending: “Atlas: Germany” is '
            'active."; null before.'
        )
    )


class FinanceLine(BaseModel):
    """One labelled line of a Finance card, such as Merchant: NOBU MALIBU."""

    model_config = ConfigDict(extra="forbid")

    label: str
    value: str


class FinanceMoney(BaseModel):
    """An amount as Atlas shows money: in the currency's minor units, and as the user reads it."""

    model_config = ConfigDict(extra="forbid")

    amount_minor: int
    currency: str = Field(description="ISO 4217, such as USD.")
    display: str = Field(description="Such as $184.50.")


class FinanceChange(BaseModel):
    """A change in one of the user's money apps, exactly as its yes makes it, once, after reading
    the record again; nothing changes before. It has no edits: the user asks Atlas for a new
    card."""

    model_config = ConfigDict(extra="forbid")

    app: str = Field(description="The app, such as Brex.")
    action: str = Field(description="Atlas's name for the change, such as memo_set.")
    lines: list[FinanceLine] = Field(
        description=(
            "The record as it stood when Atlas proposed it, then the change, such as Memo "
            "now and New memo."
        )
    )
    money: FinanceMoney | None = Field(
        description="The money involved, such as the expense's amount; null when none is."
    )
    warnings: list[str] = Field(description="What the user should know before approving.")
    outcome: str | None = Field(
        description='Once done, what the app says, such as "Brex made the change."; null before.'
    )


class PurchaseReceipt(BaseModel):
    """What a paid purchase's receipt card says beyond its item and amount: the card that paid,
    the order and its page, each only as the payer and the site gave it, never made up."""

    model_config = ConfigDict(extra="forbid")

    paid_with: str = Field(
        description=(
            "The card that paid: the Ramp Agent Card by its one-time card's last four "
            'digits ("Ramp ·· 5678"), else the Link card ("Visa ·· 4242").'
        )
    )
    order: str | None = Field(
        description=(
            'The order number the confirmation page names ("GNG-20931"); null when it names none.'
        )
    )
    page: str | None = Field(
        description=(
            "The confirmation page's https address, for Open receipt; null when the cloud "
            "computer couldn't read the page."
        )
    )


class FinancePurchase(BaseModel):
    """Something bought on a checkout Atlas filled on its cloud computer, paid with the user's Ramp
    Agent Card or a card in their Link wallet. With Link the user allows or denies it in Link,
    never here: the card follows Link's answer, and Cancel (dismiss) cancels it at Link while it
    waits. Ramp asks nobody, so a Ramp purchase waits for Buy here (Dismiss buys nothing). A
    card's number never comes here, only a Link card's brand and last four digits or the Ramp
    fund paying."""

    model_config = ConfigDict(extra="forbid")

    provider: PurchaseProvider = Field(
        description="Who pays: the Ramp Agent Card or the Link wallet."
    )
    app: str = Field(description="The app paying, Ramp or Link.")
    item: str = Field(description='What is bought, such as "SaaStr Annual 2027 ticket".')
    merchant: str = Field(description="Who sells it, and its web address.")
    site: str
    amount: FinanceMoney
    lines: list[FinanceLine] = Field(
        description="The checkout's lines, each its quantity and name with its unit amount."
    )
    card: str = Field(
        description='The card paying, such as "Ramp Agent Card (Software)" or "Visa ending 4242".'
    )
    pay_with: list[str] = Field(
        description=(
            "Pay with: every card the user could pay with when Atlas proposed it, the "
            "Ramp Agent Card first, then Link's; another is chosen by asking Atlas again."
        )
    )
    status: str | None = Field(
        description=(
            'Where it stands: with Link following Link ("Waiting for you in Link", '
            '"Allowed in Link: paying on the site", "Paid", "Denied in Link", …); with '
            'Ramp null while it waits for Buy (the key says so), then "Approved: paying '
            'on the site", "Paid", …'
        )
    )
    test: bool = Field(description="Link's test mode: a test card, nothing charged.")
    outcome: str | None = Field(
        description=(
            "Once paid, what the site said; its picture of the page comes with approval.picture."
        )
    )
    confirmation: str | None = Field(
        description="The confirmation page's words, once paid; null before."
    )
    receipt: PurchaseReceipt | None = Field(
        default=None,
        description=(
            "Once paid, its receipt, the receipt card under the chat's reply; null before "
            "and when it wasn't paid."
        ),
    )
    wallet_options: list[PurchaseWalletOption] = Field(
        default_factory=list[PurchaseWalletOption], exclude_if=lambda value: not value
    )
    expires_at: float = Field(default=0.0, exclude_if=lambda value: not value)
    expired: bool = Field(default=False, exclude_if=lambda value: not value)
    price_verified_at: float = Field(default=0.0, exclude_if=lambda value: not value)
    ship_to: str = Field(default="", exclude_if=lambda value: not value)
    return_policy: str = Field(default="", exclude_if=lambda value: not value)
    promo_note: str = Field(default="", exclude_if=lambda value: not value)
    savings_display: str = Field(default="", exclude_if=lambda value: not value)
    gift_note: str = Field(default="", exclude_if=lambda value: not value)
    buy_then_ceiling: str = Field(default="", exclude_if=lambda value: not value)


class CardCharge(BaseModel):
    """What a card that spends money or credits pays, as its card shows it and its passkey
    challenge names it (`approvals.spend_approval`): such a card goes only with the user's
    Approve plus their passkey."""

    model_config = ConfigDict(extra="forbid")

    shop: str = Field(
        description="Who is paid: the merchant, the app whose credits are spent, or Atlas."
    )
    amount: str = Field(
        description=(
            'Exactly what it pays, in its own words: "$399.00", "40 credits", "Up to $12.50".'
        )
    )
    method: str = Field(
        description=(
            'What pays: "Ramp Agent Card (Software)", "Visa ending 4242", "Your Apollo credits".'
        )
    )
    total: str | None = Field(
        default=None,
        description=(
            "The page's total beside a website's Pay button, when it names another amount "
            'than the button ("$1,296.00"); shown, never signed: the passkey signs '
            "`amount`."
        ),
    )
    cancels: bool = Field(
        default=False,
        description=(
            'Its press cancels what the user pays for (a website\'s "Cancel subscription") '
            "and pays nothing, so its card shows no amount, total or way to pay; its yes "
            "still takes the passkey."
        ),
    )
    refused: str | None = Field(
        default=None,
        description=(
            "Why its yes would be refused, said before any press, so its card offers "
            "none: a website's Pay whose button and page name no one amount "
            "(`spend_approval.NO_AMOUNT_SHOWN`). Null when it can go."
        ),
    )


class PasskeyAssertion(BaseModel):
    """The passkey's answer to a challenge `passkey.begin` issued: which one, and the signature
    this computer's passkey made over its bytes, once the user touched Touch ID or Windows
    Hello."""

    model_config = ConfigDict(extra="forbid")

    challenge_id: str = Field(min_length=1, max_length=64)
    signature: str = Field(
        min_length=1,
        max_length=2048,
        description=(
            "Base64: an X9.62 DER ECDSA signature (es256) or a PKCS#1 v1.5 one (rs256), "
            "over SHA-256."
        ),
    )
