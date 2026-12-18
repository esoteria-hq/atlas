"""Word ranking: ASCII stemming, singular/plural forms, CJK bigrams/unigrams, and fullwidth text."""

from atlas.tools.word_ranking import Entry, ranked


def test_singular_plural_and_inflected_forms_match_across_queries() -> None:
    entries = [
        Entry("reply", "Reply", "Manage email replies and copies", "reply"),
        Entry("log", "Log", "Running and logged events", "log"),
        Entry("company", "Company", "Companies and opportunities", "company"),
        Entry("shelf", "Shelf", "Taxes and addresses", "shelf"),
    ]

    assert ranked("replied", entries, 5) == ["reply"]
    assert ranked("replies", entries, 5) == ["reply"]
    assert ranked("copied", entries, 5) == ["reply"]
    assert ranked("run", entries, 5) == ["log"]
    assert ranked("log", entries, 5) == ["log"]
    assert ranked("company", entries, 5) == ["company"]
    assert ranked("opportunity", entries, 5) == ["company"]
    assert ranked("tax", entries, 5) == ["shelf"]
    assert ranked("address", entries, 5) == ["shelf"]


def test_cjk_queries_match_japanese_chinese_and_korean_without_noise() -> None:
    entries = [
        Entry("mail", "メール", "メール送信と受信", "mail"),
        Entry("calendar", "カレンダー", "予定と会議カレンダー", "calendar"),
        Entry("crm", "客户管理", "管理销售线索和邮件记录", "crm"),
        Entry("tax", "税金计算", "发票和税务申报", "tax"),
        Entry("kr", "일정관리", "캘린더 및 회의 일정", "kr"),
    ]

    assert ranked("メール", entries, 5) == ["mail"]
    assert ranked("カレンダー", entries, 5) == ["calendar"]
    assert ranked("客户管理", entries, 5) == ["crm"]
    assert ranked("邮件", entries, 5) == ["crm"]
    assert ranked("税", entries, 5) == ["tax"]
    assert ranked("캘린더", entries, 5) == ["kr"]


def test_fullwidth_ascii_and_non_ascii_latin_queries_match() -> None:
    entries = [
        Entry("notion", "Notion", "Notes and docs", "notion", ("notion",)),
        Entry("calendar", "Calendar", "Réunions et événements", "calendar"),
    ]

    assert ranked("Ｎｏｔｉｏｎ", entries, 5) == ["notion"]
    assert ranked("réunions", entries, 5) == ["calendar"]
