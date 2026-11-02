"""Single shared source of truth for Jarvis's state.

Both bridge/ (the FastAPI service the UI talks to) and hermes-plugins/jarvis/
(the tool handlers Hermes calls) import this module directly, so there is
never a second copy of state to fall out of sync — see docs/architecture.md.

Storage is deliberately boring: one SQLite file, one JSON blob per entity.
This is not a high-throughput system (a handful of panels, polled every
15-60s, plus occasional tool calls) so a KV-over-SQLite table is enough;
don't reach for a heavier store here.
"""
from __future__ import annotations

import json
import os
import sqlite3
import threading
from contextlib import contextmanager
from pathlib import Path

from shared.models import (
    AdsAccounts,
    DynamicView,
    GmailAccount,
    InboxMessage,
    MailboxAccount,
    PendingApproval,
    RealEstateDeal,
    SharedState,
    SocialPost,
    WebsiteStats,
)

DB_PATH = Path(os.environ.get("JARVIS_DB_PATH", Path(__file__).resolve().parent.parent / "jarvis.db"))

# Dynamic views are ephemeral on-demand insights, not durable records like
# deals or inbox messages — keep only the most recent N so the history
# strip in the UI (and this table) doesn't grow unbounded over a long
# session.
MAX_DYNAMIC_VIEWS = 8

_lock = threading.Lock()


def _connect() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH, check_same_thread=False)
    conn.execute("PRAGMA journal_mode=WAL")
    return conn


@contextmanager
def _db():
    with _lock:
        conn = _connect()
        try:
            yield conn
            conn.commit()
        finally:
            conn.close()


def init_db() -> None:
    with _db() as conn:
        conn.execute(
            "CREATE TABLE IF NOT EXISTS singleton (key TEXT PRIMARY KEY, value TEXT NOT NULL)"
        )
        conn.execute(
            "CREATE TABLE IF NOT EXISTS inbox_messages (id TEXT PRIMARY KEY, value TEXT NOT NULL)"
        )
        conn.execute(
            "CREATE TABLE IF NOT EXISTS real_estate_deals (id TEXT PRIMARY KEY, value TEXT NOT NULL)"
        )
        conn.execute(
            "CREATE TABLE IF NOT EXISTS social_queue (id TEXT PRIMARY KEY, value TEXT NOT NULL)"
        )
        conn.execute(
            "CREATE TABLE IF NOT EXISTS connected_accounts (account_id TEXT PRIMARY KEY, value TEXT NOT NULL)"
        )
        conn.execute(
            "CREATE TABLE IF NOT EXISTS pending_approvals (id TEXT PRIMARY KEY, value TEXT NOT NULL)"
        )
        conn.execute(
            "CREATE TABLE IF NOT EXISTS dynamic_views (id TEXT PRIMARY KEY, created_at REAL NOT NULL, value TEXT NOT NULL)"
        )
        conn.execute(
            "CREATE TABLE IF NOT EXISTS gmail_accounts (account_id TEXT PRIMARY KEY, value TEXT NOT NULL)"
        )
        conn.execute(
            "CREATE TABLE IF NOT EXISTS mailbox_accounts (account_id TEXT PRIMARY KEY, value TEXT NOT NULL)"
        )
    # jarvis.db holds plaintext-ish credentials (OAuth tokens, app
    # passwords) — restrict to owner-only, same as the Gmail token file
    # this replaced. Safe to call every time; chmod is idempotent.
    if DB_PATH.exists():
        os.chmod(DB_PATH, 0o600)


def _get_singleton(conn: sqlite3.Connection, key: str, default: dict) -> dict:
    row = conn.execute("SELECT value FROM singleton WHERE key = ?", (key,)).fetchone()
    return json.loads(row[0]) if row else default


def _set_singleton(conn: sqlite3.Connection, key: str, value: dict) -> None:
    conn.execute(
        "INSERT INTO singleton (key, value) VALUES (?, ?) "
        "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
        (key, json.dumps(value)),
    )


def _table_rows(conn: sqlite3.Connection, table: str) -> list[dict]:
    return [json.loads(r[0]) for r in conn.execute(f"SELECT value FROM {table}").fetchall()]


def _table_upsert(conn: sqlite3.Connection, table: str, id_col: str, item: dict) -> None:
    conn.execute(
        f"INSERT INTO {table} ({id_col}, value) VALUES (?, ?) "
        f"ON CONFLICT({id_col}) DO UPDATE SET value = excluded.value",
        (item[id_col], json.dumps(item)),
    )


# -- Jarvis mode / last response -------------------------------------------------

def get_mode_and_response() -> tuple[str, str]:
    with _db() as conn:
        s = _get_singleton(conn, "jarvis", {"jarvis_mode": "idle", "last_response": ""})
        return s["jarvis_mode"], s["last_response"]


def set_mode(mode: str) -> None:
    with _db() as conn:
        s = _get_singleton(conn, "jarvis", {"jarvis_mode": "idle", "last_response": ""})
        s["jarvis_mode"] = mode
        _set_singleton(conn, "jarvis", s)


def set_last_response(text: str) -> None:
    with _db() as conn:
        s = _get_singleton(conn, "jarvis", {"jarvis_mode": "idle", "last_response": ""})
        s["last_response"] = text
        _set_singleton(conn, "jarvis", s)


def set_expanded_panel(panel: str | None) -> None:
    with _db() as conn:
        _set_singleton(conn, "expanded_panel", {"value": panel})


# -- Inbox -------------------------------------------------------------------

def upsert_inbox_message(msg: InboxMessage) -> None:
    with _db() as conn:
        _table_upsert(conn, "inbox_messages", "id", msg.model_dump())


def prune_inbox(account_id: str, keep_ids: set[str]) -> int:
    """Drop this account's stored messages that are no longer unread in the inbox
    (read, archived or deleted). Without this the list only ever grew."""
    with _db() as conn:
        rows = conn.execute("SELECT id FROM inbox_messages WHERE id LIKE ?", (f"{account_id}:%",)).fetchall()
        gone = [r[0] for r in rows if r[0] not in keep_ids]
        conn.executemany("DELETE FROM inbox_messages WHERE id = ?", [(g,) for g in gone])
        return len(gone)


def list_inbox_messages() -> list[InboxMessage]:
    with _db() as conn:
        return [InboxMessage(**r) for r in _table_rows(conn, "inbox_messages")]


# -- Gmail accounts (multi-account — see shared.models.GmailAccount) ---------

def upsert_gmail_account(account: GmailAccount) -> None:
    with _db() as conn:
        _table_upsert(conn, "gmail_accounts", "account_id", account.model_dump())


def list_gmail_accounts() -> list[GmailAccount]:
    with _db() as conn:
        return [GmailAccount(**r) for r in _table_rows(conn, "gmail_accounts")]


def get_gmail_account(account_id: str) -> GmailAccount | None:
    with _db() as conn:
        row = conn.execute(
            "SELECT value FROM gmail_accounts WHERE account_id = ?", (account_id,)
        ).fetchone()
    return GmailAccount(**json.loads(row[0])) if row else None


# -- Mailbox accounts (IMAP/SMTP — see shared.models.MailboxAccount) ---------

def upsert_mailbox_account(account: MailboxAccount) -> None:
    with _db() as conn:
        _table_upsert(conn, "mailbox_accounts", "account_id", account.model_dump())


def list_mailbox_accounts() -> list[MailboxAccount]:
    with _db() as conn:
        return [MailboxAccount(**r) for r in _table_rows(conn, "mailbox_accounts")]


def get_mailbox_account(account_id: str) -> MailboxAccount | None:
    with _db() as conn:
        row = conn.execute(
            "SELECT value FROM mailbox_accounts WHERE account_id = ?", (account_id,)
        ).fetchone()
    return MailboxAccount(**json.loads(row[0])) if row else None


# -- Ads / website (small enough to be singletons) ---------------------------

def get_ads_accounts() -> AdsAccounts:
    with _db() as conn:
        return AdsAccounts(**_get_singleton(conn, "ads_accounts", AdsAccounts().model_dump()))


def set_ads_accounts(accounts: AdsAccounts) -> None:
    with _db() as conn:
        _set_singleton(conn, "ads_accounts", accounts.model_dump())


def get_website_stats() -> WebsiteStats:
    with _db() as conn:
        return WebsiteStats(**_get_singleton(conn, "website", WebsiteStats().model_dump()))


def set_website_stats(stats: WebsiteStats) -> None:
    with _db() as conn:
        _set_singleton(conn, "website", stats.model_dump())


# -- Conversation history --------------------------------------------------
# Reported live: "why is Jarvis not able to review prior messages" — every
# turn logged history=0 in Hermes's own logs, no exceptions. Root cause: the
# bridge was sending {"conversation": "jarvis-main"} to POST /v1/runs, but
# that endpoint's handler (gateway/platforms/api_server.py) never reads a
# "conversation" field at all — that name-based lookup only exists for the
# separate /v1/responses endpoint. /v1/runs only honors an explicit
# `conversation_history` array in the request body, so the bridge has to
# track and resend it itself on every call; there's no server-side session
# state to lean on. Persisted here (not just an in-memory list in
# voice_turn.py) specifically so it survives a bridge restart — this
# project's history is full of exactly that happening mid-session.
MAX_CONVERSATION_MESSAGES = int(os.environ.get("JARVIS_CONVERSATION_HISTORY_MAX", 20))


def get_conversation_history() -> list[dict]:
    with _db() as conn:
        return _get_singleton(conn, "conversation_history", {"messages": []})["messages"]


def append_conversation_turn(user_message: str, assistant_message: str) -> None:
    with _db() as conn:
        history = _get_singleton(conn, "conversation_history", {"messages": []})["messages"]
        history.append({"role": "user", "content": user_message})
        if assistant_message.strip():
            history.append({"role": "assistant", "content": assistant_message})
        # Capped by message count, not tokens — simple and consistent with
        # this codebase's other tunables, and bounds how much every future
        # turn's prompt grows by regardless of how verbose past turns were.
        history = history[-MAX_CONVERSATION_MESSAGES:]
        _set_singleton(conn, "conversation_history", {"messages": history})


# -- Real estate ---------------------------------------------------------------

def upsert_deal(deal: RealEstateDeal) -> None:
    with _db() as conn:
        _table_upsert(conn, "real_estate_deals", "id", deal.model_dump())


def list_deals() -> list[RealEstateDeal]:
    with _db() as conn:
        return [RealEstateDeal(**r) for r in _table_rows(conn, "real_estate_deals")]


# -- Social ----------------------------------------------------------------

def upsert_social_post(post: SocialPost) -> None:
    with _db() as conn:
        _table_upsert(conn, "social_queue", "id", post.model_dump())


def list_social_queue() -> list[SocialPost]:
    with _db() as conn:
        return [SocialPost(**r) for r in _table_rows(conn, "social_queue")]


def upsert_connected_account(account: dict) -> None:
    """account is a ConnectedAccount.model_dump(); kept as dict to avoid a
    circular import with shared.models.ConnectedAccount at call sites that
    don't otherwise need it."""
    with _db() as conn:
        _table_upsert(conn, "connected_accounts", "account_id", account)


def list_connected_accounts(platform: str | None = None) -> list[dict]:
    with _db() as conn:
        rows = _table_rows(conn, "connected_accounts")
    return [r for r in rows if platform is None or r["platform"] == platform]


# -- Approvals ----------------------------------------------------------------

def create_pending_approval(approval: PendingApproval) -> None:
    with _db() as conn:
        _table_upsert(conn, "pending_approvals", "id", approval.model_dump())


def list_pending_approvals(status: str = "pending") -> list[PendingApproval]:
    with _db() as conn:
        rows = _table_rows(conn, "pending_approvals")
    return [PendingApproval(**r) for r in rows if status is None or r["status"] == status]


def get_approval(approval_id: str) -> PendingApproval | None:
    with _db() as conn:
        row = conn.execute(
            "SELECT value FROM pending_approvals WHERE id = ?", (approval_id,)
        ).fetchone()
    return PendingApproval(**json.loads(row[0])) if row else None


def resolve_approval(approval_id: str, status: str, resolved_at: float) -> None:
    approval = get_approval(approval_id)
    if approval is None:
        raise KeyError(f"no pending approval with id {approval_id}")
    approval.status = status
    approval.resolved_at = resolved_at
    with _db() as conn:
        _table_upsert(conn, "pending_approvals", "id", approval.model_dump())


# -- Dynamic views (AI-generated charts/tables) -------------------------------

def upsert_dynamic_view(view: DynamicView) -> None:
    with _db() as conn:
        conn.execute(
            "INSERT INTO dynamic_views (id, created_at, value) VALUES (?, ?, ?) "
            "ON CONFLICT(id) DO UPDATE SET created_at = excluded.created_at, value = excluded.value",
            (view.id, view.created_at, json.dumps(view.model_dump())),
        )
        # Trim to the most recent MAX_DYNAMIC_VIEWS — cheap enough to just
        # do on every insert given how infrequent these are (on-demand,
        # not polled).
        conn.execute(
            "DELETE FROM dynamic_views WHERE id NOT IN ("
            "  SELECT id FROM dynamic_views ORDER BY created_at DESC LIMIT ?"
            ")",
            (MAX_DYNAMIC_VIEWS,),
        )


def list_dynamic_views() -> list[DynamicView]:
    with _db() as conn:
        rows = conn.execute(
            "SELECT value FROM dynamic_views ORDER BY created_at DESC"
        ).fetchall()
    return [DynamicView(**json.loads(r[0])) for r in rows]


# -- Full snapshot, for GET /api/state ----------------------------------------

def get_full_state() -> SharedState:
    mode, last_response = get_mode_and_response()
    with _db() as conn:
        expanded = _get_singleton(conn, "expanded_panel", {"value": None})["value"]
    return SharedState(
        jarvis_mode=mode,
        last_response=last_response,
        inbox_messages=list_inbox_messages(),
        ads_accounts=get_ads_accounts(),
        website=get_website_stats(),
        real_estate_deals=list_deals(),
        social_queue=list_social_queue(),
        pending_approvals=list_pending_approvals(status=None),
        dynamic_views=list_dynamic_views(),
        expanded_panel=expanded,
    )
