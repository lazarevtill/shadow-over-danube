"""Which player each bot message in the masters group belongs to. Kept in SQLite so replies survive restarts."""

import sqlite3
from pathlib import Path


class Links:
    def __init__(self, path: Path):
        self.db = sqlite3.connect(path)
        self.db.execute(
            "CREATE TABLE IF NOT EXISTS links ("
            " chat_id INTEGER NOT NULL,"
            " message_id INTEGER NOT NULL,"
            " player_id INTEGER NOT NULL,"
            " PRIMARY KEY (chat_id, message_id))"
        )
        self.db.commit()

    def add(self, chat_id: int, message_id: int, player_id: int) -> None:
        self.db.execute("INSERT OR REPLACE INTO links VALUES (?, ?, ?)", (chat_id, message_id, player_id))
        self.db.commit()

    def player_for(self, chat_id: int, message_id: int) -> int | None:
        row = self.db.execute(
            "SELECT player_id FROM links WHERE chat_id = ? AND message_id = ?", (chat_id, message_id)
        ).fetchone()
        return row[0] if row else None


def reply_target(links: Links, chat_id: int, masters_chat_id: int | None, replied_message_id: int | None) -> int | None:
    """The player a master's message goes to, or None if it is not a reply to a player's message in the masters group."""
    if masters_chat_id is None or chat_id != masters_chat_id or replied_message_id is None:
        return None
    return links.player_for(chat_id, replied_message_id)
