"""The person and workspace or CRM account a provider authorization belongs to."""

from dataclasses import dataclass

from atlas.crm_account import CrmAccount
from atlas.workspace import Workspace


@dataclass(frozen=True)
class Account:
    """The person signed in, with a Slack/Notion workspace or the user's CRM account; an Apollo
    sign-in is one user (`member`) of one Apollo team (`team`)."""

    address: str
    name: str
    workspace: Workspace | None = None
    member: str = ""
    crm: CrmAccount | None = None
    team: str = ""

    @property
    def key(self) -> str:
        """Workspace/member, CRM account/user, Apollo team/user, GitHub member or address
        identifies an account."""
        if self.workspace:
            return f"{self.workspace.id}:{self.member}"
        if self.team:
            return f"{self.team}:{self.member}"
        return f"{self.crm.id}:{self.crm.user}" if self.crm else (self.member or self.address)
