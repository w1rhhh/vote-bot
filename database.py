import json
import logging
import sqlite3
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional, Tuple

logger = logging.getLogger(__name__)


class Database:
    """Лёгкая обёртка над SQLite (WAL) с атомарной защитой от повторного голосования."""

    def __init__(self, db_path: Path):
        self.db_path = db_path
        self.conn = sqlite3.connect(str(db_path), check_same_thread=False)
        self.conn.row_factory = sqlite3.Row
        self._init_schema()

    def _init_schema(self) -> None:
        with self.conn:
            self.conn.execute("PRAGMA journal_mode=WAL;")
            self.conn.execute("PRAGMA synchronous=NORMAL;")
            self.conn.execute(
                """
                CREATE TABLE IF NOT EXISTS votes (
                    user_id      INTEGER PRIMARY KEY,
                    candidate_id INTEGER NOT NULL,
                    username     TEXT,
                    created_at   TEXT NOT NULL
                )
                """
            )
            self.conn.execute(
                """
                CREATE INDEX IF NOT EXISTS idx_votes_candidate
                ON votes (candidate_id, created_at)
                """
            )
            self.conn.execute(
                """
                CREATE TABLE IF NOT EXISTS settings (
                    key   TEXT PRIMARY KEY,
                    value TEXT NOT NULL
                )
                """
            )
            self.conn.execute(
                "INSERT OR IGNORE INTO settings (key, value) VALUES ('voting_open', '1')"
            )

    def migrate_from_legacy(self, votes_path: Path, state_path: Path) -> int:
        """Переносит голоса из старого votes.json и состояние из state.json (один раз)."""
        migrated = 0

        if votes_path.exists():
            try:
                raw = json.loads(votes_path.read_text(encoding="utf-8"))
                rows = []
                if isinstance(raw, list):
                    for item in raw:
                        if item.get("user_id") and item.get("candidate_id"):
                            rows.append(
                                (
                                    int(item["user_id"]),
                                    int(item["candidate_id"]),
                                    item.get("username"),
                                    item.get("timestamp") or datetime.now().isoformat(),
                                )
                            )
                elif isinstance(raw, dict):
                    for uid, cid in raw.items():
                        if str(uid).isdigit():
                            rows.append((int(uid), int(cid), None, datetime.now().isoformat()))

                if rows:
                    with self.conn:
                        cur = self.conn.executemany(
                            """
                            INSERT OR IGNORE INTO votes (user_id, candidate_id, username, created_at)
                            VALUES (?, ?, ?, ?)
                            """,
                            rows,
                        )
                        migrated = cur.rowcount

                backup = votes_path.with_suffix(".json.bak")
                votes_path.rename(backup)
                logger.info("Мигрировано %d голосов из %s (бэкап: %s)", migrated, votes_path.name, backup.name)
            except Exception as e:
                logger.error("Ошибка миграции %s: %s", votes_path, e)

        if state_path.exists():
            try:
                state = json.loads(state_path.read_text(encoding="utf-8"))
                if isinstance(state, dict) and "voting_open" in state:
                    self.set_voting_open(bool(state["voting_open"]))
                state_path.rename(state_path.with_suffix(".json.bak"))
            except Exception as e:
                logger.error("Ошибка миграции %s: %s", state_path, e)

        return migrated

    def is_voting_open(self) -> bool:
        row = self.conn.execute(
            "SELECT value FROM settings WHERE key = 'voting_open'"
        ).fetchone()
        return bool(row and row["value"] == "1")

    def set_voting_open(self, is_open: bool) -> None:
        with self.conn:
            self.conn.execute(
                "INSERT OR REPLACE INTO settings (key, value) VALUES ('voting_open', ?)",
                ("1" if is_open else "0",),
            )

    def toggle_voting(self) -> bool:
        new_state = not self.is_voting_open()
        self.set_voting_open(new_state)
        return new_state

    def get_user_vote(self, user_id: int) -> Optional[int]:
        row = self.conn.execute(
            "SELECT candidate_id FROM votes WHERE user_id = ?",
            (user_id,),
        ).fetchone()
        return int(row["candidate_id"]) if row else None

    def add_vote(self, user_id: int, candidate_id: int, username: Optional[str]) -> bool:
        """Записывает голос. Возвращает False, если пользователь уже голосовал."""
        try:
            with self.conn:
                self.conn.execute(
                    """
                    INSERT INTO votes (user_id, candidate_id, username, created_at)
                    VALUES (?, ?, ?, ?)
                    """,
                    (user_id, candidate_id, username, datetime.now().isoformat()),
                )
            return True
        except sqlite3.IntegrityError:
            return False

    def get_stats(self) -> Tuple[int, Dict[int, Tuple[int, str]]]:
        """Возвращает (всего_голосов, {candidate_id: (кол-во, время_первого_голоса)})."""
        rows = self.conn.execute(
            """
            SELECT candidate_id, COUNT(*) AS cnt, MIN(created_at) AS first_ts
            FROM votes
            GROUP BY candidate_id
            """
        ).fetchall()
        stats = {int(r["candidate_id"]): (int(r["cnt"]), str(r["first_ts"])) for r in rows}
        total = sum(cnt for cnt, _ in stats.values())
        return total, stats

    def get_all_votes(self) -> List[Dict]:
        rows = self.conn.execute(
            "SELECT user_id, username, candidate_id, created_at FROM votes ORDER BY created_at ASC"
        ).fetchall()
        return [dict(r) for r in rows]

    def close(self) -> None:
        self.conn.close()
