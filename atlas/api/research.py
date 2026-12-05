"""The user enables public research sources without creating an account connection."""

from __future__ import annotations

from typing import TYPE_CHECKING

from atlas import config
from atlas.api.contracts.registry_research import RESEARCH_ENABLE, RESEARCH_SOURCES
from atlas.api.contracts.research import (
    ResearchEnableParams,
    ResearchSourcesParams,
    ResearchSourcesResult,
    ResearchSourceView,
)
from atlas.api.method_answers import answered_by

if TYPE_CHECKING:
    from atlas.api.ws import RpcConnection


async def sources(connection: RpcConnection, _: ResearchSourcesParams) -> ResearchSourcesResult:
    return ResearchSourcesResult(
        sources=[
            ResearchSourceView(
                id="hacker_news",
                name="Hacker News",
                enabled=config.public_research_enabled("hacker_news"),
                available=True,
                description=(
                    "Public stories, topic search and bounded comments. "
                    "No account or API key required."
                ),
            ),
            ResearchSourceView(
                id="polymarket",
                name="Polymarket",
                enabled=config.public_research_enabled("polymarket"),
                available=True,
                description=(
                    "Public market discovery, outcomes and dated order books. No wallet "
                    "or key required."
                ),
            ),
            *[
                ResearchSourceView(
                    id=identity,
                    name=name,
                    enabled=False,
                    available=False,
                    description=description,
                    problem=problem,
                )
                for identity, name, description, problem in (
                    (
                        "linkedin_jobs",
                        "LinkedIn jobs",
                        "Dedicated job search is tracked separately from limited public profiles.",
                        (
                            "Select a permitted job-search provider and verify its API contract "
                            "before use."
                        ),
                    ),
                    (
                        "reddit",
                        "Reddit",
                        "Official public discussion research requires approved application access.",
                        (
                            "Written commercial approval, negotiated pricing and "
                            "retention/deletion support are pending."
                        ),
                    ),
                    (
                        "grok",
                        "Grok research",
                        "Optional cited web/X research backend; Atlas's own web search remains the "
                        "default.",
                        (
                            "Unavailable: no provider-enforced bound on every billable resource "
                            "has been established."
                        ),
                    ),
                    (
                        "xquik_monitors",
                        "Xquik remote monitors",
                        "Connecting Xquik supports bounded reads and starts no remote monitor.",
                        (
                            "Unavailable: recurring charges need a provider-enforced total bound "
                            "even if shutdown fails."
                        ),
                    ),
                )
                if identity != "reddit" or not _reddit_ready(connection)
            ],
        ]
    )


async def enable(connection: RpcConnection, params: ResearchEnableParams) -> ResearchSourcesResult:
    config.save_public_research(params.source, params.enabled)
    return await sources(connection, ResearchSourcesParams())


def _reddit_ready(connection: RpcConnection) -> bool:
    provider = connection.accounts.providers.get("reddit")
    if provider is None:
        return False
    try:
        config.reddit_access(provider.app.client_id)
        return True
    except ValueError:
        return False


RESEARCH_ANSWERS = (
    answered_by(RESEARCH_SOURCES, sources),
    answered_by(RESEARCH_ENABLE, enable),
)
