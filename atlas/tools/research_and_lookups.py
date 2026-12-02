"""The public research tools by the source each reads, and Atlas's own paid lookups, named once for
the toolsets (`toolsets`), the research fences (`research_authority`), the capability line
(`capabilities`) and discovery (`discovery_tools`)."""

# Each public research tool and the source it reads, by name, never by a prefix: its fences gate
# it on its source (`research_authority`), the capability line names it by its source
# (`capabilities`) and discovery finds its using-guides by it (`discovery_tools`). Hacker News and
# Polymarket are switches on the Profile; every other source is one of the user's connections,
# and ScrapeCreators serves TikTok, LinkedIn and YouTube's transcripts, each a product of its own
# on that connection (docs/specs/2026-10-11-public-research-connections.md).
RESEARCH_SOURCES: dict[str, str] = {
    "SearchHackerNews": "hacker_news",
    "ReadHackerNewsItem": "hacker_news",
    "ListHackerNewsStories": "hacker_news",
    "ListPolymarketEvents": "polymarket",
    "ReadPolymarketItem": "polymarket",
    "ReadPolymarketOrderBook": "polymarket",
    "SearchYouTube": "youtube",
    "ReadYouTubeItem": "youtube",
    "ListYouTubePlaylistVideos": "youtube",
    "ListYouTubeComments": "youtube",
    "ReadYouTubeTranscript": "youtube_transcripts",
    "SearchReddit": "reddit",
    "ReadRedditPost": "reddit",
    "ListSubredditPosts": "reddit",
    "SearchX": "x_official",
    "ReadXPost": "x_official",
    "ListXUserPosts": "x_official",
    "ReadXThread": "x_official",
    "SearchXquik": "xquik",
    "ReadXquikPost": "xquik",
    "ListXquikUserPosts": "xquik",
    "ReadXquikThread": "xquik",
    "SearchTikTok": "tiktok",
    "ReadTikTokVideo": "tiktok",
    "ReadTikTokProfile": "tiktok",
    "ListTikTokVideos": "tiktok",
    "ListTikTokComments": "tiktok",
    "ReadTikTokTranscript": "tiktok",
    "ReadLinkedInProfile": "linkedin",
    "ReadLinkedInCompany": "linkedin",
    "ListLinkedInCompanyPosts": "linkedin",
}
# The sources ScrapeCreators serves, each a product switched on in the user's connection to it.
SCRAPECREATORS_PRODUCTS = frozenset({"tiktok", "linkedin", "youtube_transcripts"})


def research_tools(*sources: str) -> frozenset[str]:
    """The public research tools that read any of `sources`."""
    return frozenset(name for name, source in RESEARCH_SOURCES.items() if source in sources)


# Atlas's own paid lookups: the four finders the user's Sales quote pays for, and the data
# partner's operations, which discovery points at the using-atlas-lookups guide. A Subagent gets
# them only while a quote the user paid covers its task (`harness.delegation`).
PROSPECT_FINDS = (
    "FindProspectCompanies",
    "FindProspects",
    "FindProspectEmails",
    "FindProspectPhones",
)
PARTNER_DATA = (
    "FindPartnerPeople",
    "FindPartnerEmployees",
    "FindPartnerDecisionMaker",
    "FindPartnerCompanies",
    "FindPartnerHiringCompanies",
    "FindPartnerCompaniesByPeople",
    "FindPartnerJobs",
    "ListPartnerCompanyJobs",
    "ReadPartnerPerson",
    "FindPartnerPersonByEmail",
    "FindPartnerPersonByPhone",
    "ReadPartnerCompany",
    "GetPartnerCompanyLinkedIn",
    "GetPartnerCompanyDomain",
    "GetPartnerEmployeeCountries",
    "GetPartnerEmployeeDepartments",
    "GetPartnerWorkEmail",
    "GetPartnerPhone",
    "GetPartnerStatus",
    "ReadPartnerResult",
)
ATLAS_LOOKUPS = frozenset({*PROSPECT_FINDS, *PARTNER_DATA})
