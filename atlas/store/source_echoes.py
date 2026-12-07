"""Exact successful send receipts identify Atlas echoes without discarding the user's own work."""

import sqlite3


def slack(
    database: sqlite3.Connection, connection_id: str, channel: str, timestamps: list[str]
) -> list[str]:
    if not timestamps:
        return []
    marks = ",".join("?" for _ in timestamps[:100])
    return [
        row[0]
        for row in database.execute(
            "SELECT result_id FROM approvals WHERE connection_id=? AND kind='slack.send' "
            "AND status='sent' AND json_extract(payload,'$.destination.channel_id')=? "
            f"AND result_id IN ({marks}) ORDER BY result_id",
            (connection_id, channel, *timestamps[:100]),
        )
    ]


def mail(database: sqlite3.Connection, connection_id: str, provider_ids: list[str]) -> list[str]:
    """Exact successful Atlas send receipts annotate echoes; independent sends remain events."""
    if not provider_ids:
        return []
    ids = list(dict.fromkeys(provider_ids[:100]))
    marks = ",".join("?" for _ in ids)
    return [
        row[0]
        for row in database.execute(
            "SELECT DISTINCT result_id FROM approvals WHERE connection_id=? "
            "AND kind='email.send' AND status='sent' "
            f"AND result_id IN ({marks}) ORDER BY result_id",
            (connection_id, *ids),
        )
    ]
