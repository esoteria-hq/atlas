"""Selected ScrapeCreators products, with admission for every charged attempt at the connection."""

from typing import Any

from atlas.connections.clients import Clients, ResearchLine
from atlas.integrations import (
    scrapecreators,
    scrapecreators_linkedin,
    scrapecreators_tiktok,
    scrapecreators_youtube,
)


class ScrapeCreators:
    async def profile(self, line: ResearchLine, handle: str) -> dict[str, Any]:
        handle = scrapecreators.handle(handle)
        return await line.call(
            lambda key: line.research_call(
                "tiktok_profile", lambda: scrapecreators.profile(line.http, key, handle)
            )
        )

    async def videos(self, line: ResearchLine, handle: str, cursor: str | None) -> dict[str, Any]:
        handle = scrapecreators.handle(handle)
        return await line.call(
            lambda key: line.research_call(
                "tiktok_videos",
                lambda: scrapecreators.videos(line.http, key, handle, cursor),
            )
        )

    async def search(
        self,
        line: ResearchLine,
        query: str,
        date_posted: str,
        sort_by: str,
        cursor: str | None,
    ) -> dict[str, Any]:
        scrapecreators_tiktok.search_filters(query, date_posted, sort_by)
        return await line.call(
            lambda key: line.research_call(
                "tiktok_search",
                lambda: scrapecreators_tiktok.search(
                    line.http, key, query, date_posted, sort_by, cursor
                ),
            )
        )

    async def read(self, line: ResearchLine, handle: str, identifier: str) -> dict[str, Any]:
        scrapecreators_tiktok.video_url(handle, identifier)
        return await line.call(
            lambda key: line.research_call(
                "tiktok_read",
                lambda: scrapecreators_tiktok.read(line.http, key, handle, identifier),
            )
        )

    async def transcript(
        self, line: ResearchLine, handle: str, identifier: str, language: str
    ) -> dict[str, Any]:
        scrapecreators_tiktok.video_url(handle, identifier)
        scrapecreators_tiktok.transcript_language(language)
        return await line.call(
            lambda key: line.research_call(
                "tiktok_transcript",
                lambda: scrapecreators_tiktok.transcript(
                    line.http, key, handle, identifier, language
                ),
            )
        )

    async def comments(
        self,
        line: ResearchLine,
        handle: str,
        identifier: str,
        parent: str | None,
        cursor: str | None,
    ) -> dict[str, Any]:
        scrapecreators_tiktok.video_url(handle, identifier)
        scrapecreators_tiktok.comment_id(parent)
        operation = "tiktok_replies" if parent else "tiktok_comments"
        return await line.call(
            lambda key: line.research_call(
                operation,
                lambda: scrapecreators_tiktok.comments(
                    line.http, key, handle, identifier, parent, cursor
                ),
            )
        )

    async def linkedin_profile(self, line: ResearchLine, slug: str, limit: int) -> dict[str, Any]:
        scrapecreators_linkedin.public_url("in", slug)
        return await line.call(
            lambda key: line.research_call(
                "linkedin_profile",
                lambda: scrapecreators_linkedin.profile(line.http, key, slug, limit),
            )
        )

    async def linkedin_company(self, line: ResearchLine, slug: str) -> dict[str, Any]:
        scrapecreators_linkedin.public_url("company", slug)
        return await line.call(
            lambda key: line.research_call(
                "linkedin_company", lambda: scrapecreators_linkedin.company(line.http, key, slug)
            )
        )

    async def linkedin_posts(self, line: ResearchLine, slug: str, page: int) -> dict[str, Any]:
        scrapecreators_linkedin.public_url("company", slug)
        if not 1 <= page <= 7:
            raise ValueError(
                "LinkedIn company posts are available for at most seven provider pages."
            )
        return await line.call(
            lambda key: line.research_call(
                "linkedin_posts",
                lambda: scrapecreators_linkedin.posts(line.http, key, slug, page),
            )
        )

    async def youtube_transcript(
        self, line: ResearchLine, identifier: str, language: str | None
    ) -> dict[str, Any]:
        identifier = scrapecreators_youtube.video_id(identifier)
        scrapecreators_youtube.language_code(language)
        return await line.call(
            lambda key: line.research_call(
                "youtube_transcript",
                lambda: scrapecreators_youtube.transcript(line.http, key, identifier, language),
            )
        )


CLIENTS = Clients(
    products={
        "tiktok": "TikTok",
        "linkedin": "LinkedIn public",
        "youtube_transcripts": "YouTube transcripts",
    },
    scrapecreators=ScrapeCreators(),
)
