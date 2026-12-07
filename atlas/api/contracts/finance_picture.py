"""Finance's money picture (`finance.picture`): what the user's money apps say now, read when the
user opens Finance or asks, and kept nowhere
(docs/adr/2026-11-18-the-round-never-reads-money-apps.md)."""

from pydantic import BaseModel, ConfigDict, Field


class FinancePictureParams(BaseModel):
    model_config = ConfigDict(extra="forbid")


class PictureAmount(BaseModel):
    """A figure's amount in one currency, and the apps whose answers hold it."""

    model_config = ConfigDict(extra="forbid")

    currency: str
    amount_minor: int
    apps: list[str]


class PictureFigure(BaseModel):
    """One figure: an amount per currency, never added across currencies, and the apps it was read
    from. No amounts from apps that answered means none (nothing overdue); no apps means no
    connected app that answered says it."""

    model_config = ConfigDict(extra="forbid")

    amounts: list[PictureAmount]
    apps: list[str]


class FinancePicture(BaseModel):
    model_config = ConfigDict(extra="forbid")

    cash: PictureFigure
    owed_to_you: PictureFigure
    overdue: PictureFigure
    spent_this_month: PictureFigure
    read_at: float = Field(description="Unix seconds.")
    failed: list[str] = Field(
        description="The apps that didn't answer, by name: their figures are left out."
    )
    cut: list[str] = Field(
        description=(
            "The apps with more unpaid invoices than the picture reads (1,000 each), by name: "
            "what is owed and overdue holds only their newest 1,000."
        )
    )
