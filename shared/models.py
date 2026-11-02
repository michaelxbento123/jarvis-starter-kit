"""Shared state model — Section 8 of docs/build-spec.md, as real types.

Imported by both bridge/ and hermes-plugins/jarvis/ so there is exactly one
definition of what Jarvis's state looks like. Mirrored (by hand, kept in
sync manually) in shared/types.ts for the UI.
"""
from __future__ import annotations

import time
import uuid
from typing import Literal

from pydantic import BaseModel, Field

JarvisMode = Literal["idle", "listening", "thinking", "speaking"]


def _id() -> str:
    return uuid.uuid4().hex[:12]


def _now() -> float:
    return time.time()


class InboxMessage(BaseModel):
    id: str = Field(default_factory=_id)
    account_id: str = "primary"  # which connected Gmail account this came from
    sender: str
    subject: str
    snippet: str
    received_at: float
    important: bool = False
    flag_reason: str | None = None
    thread_id: str | None = None


class GmailAccount(BaseModel):
    """A connected Gmail inbox. Credentials live here (in the shared store),
    not in a token file on disk — one source of truth, consistent with how
    everything else in this project is stored, and it means a fresh clone
    of jarvis.db carries working auth rather than needing files copied
    alongside it. `account_id` is a short slug you choose when connecting
    (see scripts/connect_gmail_account.py) — "personal", "work", whatever
    you want to call it when addressing a specific inbox by voice.
    """
    account_id: str
    email_address: str
    credentials_json: str  # google.oauth2.credentials.Credentials.to_json()
    status: Literal["active", "expired", "revoked"] = "active"
    connected_at: float = Field(default_factory=_now)


class AdsAccountMetrics(BaseModel):
    spend: float = 0.0
    conversions: float = 0.0
    ctr: float = 0.0
    cpa: float = 0.0
    trend: list[float] = Field(default_factory=list)
    updated_at: float = Field(default_factory=_now)


class AdsAccounts(BaseModel):
    main: AdsAccountMetrics = Field(default_factory=AdsAccountMetrics)
    brand: AdsAccountMetrics = Field(default_factory=AdsAccountMetrics)


class WebsiteStats(BaseModel):
    visitors: int = 0
    orders: int = 0
    conversion_rate: float = 0.0
    trend: list[float] = Field(default_factory=list)
    updated_at: float = Field(default_factory=_now)


class LegalFlags(BaseModel):
    liens: list[str] = Field(default_factory=list)
    open_mortgage_balance: float | None = None
    tax_delinquency_amount: float | None = None
    probate_status: str | None = None
    code_violations: list[str] = Field(default_factory=list)
    zoning: str | None = None


class RealEstateDeal(BaseModel):
    id: str = Field(default_factory=_id)
    address: str
    county: Literal["Hernando", "Pasco", "Pinellas"]
    owner_name: str | None = None
    owner_contact: dict | None = None  # phone/email/mailing address, from skip trace
    source: str  # which public-record feed this came from
    arv: float | None = None
    repair_estimate: float | None = None
    wholesale_fee: float = 10000.0
    mao: float | None = None
    spread: float | None = None
    reasoning: str | None = None  # "why this is a deal", not just the numbers
    legal: LegalFlags = Field(default_factory=LegalFlags)
    compliance_status: Literal["not_reviewed", "compliant", "needs_review", "blocked"] = "not_reviewed"
    compliance_notes: list[str] = Field(default_factory=list)
    created_at: float = Field(default_factory=_now)


class SocialPost(BaseModel):
    id: str = Field(default_factory=_id)
    platform: Literal["instagram", "facebook", "tiktok"]
    account_id: str
    caption: str
    media_ref: str | None = None
    scheduled_at: float | None = None
    posted_at: float | None = None
    status: Literal["queued", "posted", "failed"] = "queued"
    error: str | None = None


class ConnectedAccount(BaseModel):
    platform: Literal["instagram", "facebook", "tiktok"]
    account_id: str
    display_name: str | None = None
    # Stored as-is in jarvis.db — not encrypted. Protected only by the
    # database file's OS permissions (state_store chmod's it 600 on
    # creation), same trust model as GmailAccount's OAuth token and
    # MailboxAccount's app password below. See docs/credentials.md.
    access_token: str
    status: Literal["active", "expired", "revoked"] = "active"
    connected_at: float = Field(default_factory=_now)


class MailboxAccount(BaseModel):
    """A non-Gmail mailbox connected via IMAP/SMTP with an app-specific
    password — the only integration path for iCloud (Apple has no
    third-party Mail API) and works for many personal Outlook/other
    providers too. Less capable than the Gmail API integration (no
    server-side search syntax, a "draft" is a folder APPEND not a
    first-class object) but feeds the same InboxMessage store and the
    same approval-gated send pattern (see shared/actions.py).
    """
    account_id: str
    provider: Literal["icloud", "outlook", "imap"]
    email_address: str
    imap_host: str
    imap_port: int = 993
    smtp_host: str
    smtp_port: int = 587
    password: str  # app-specific password — plaintext in jarvis.db, see ConnectedAccount's note above
    drafts_folder: str = "Drafts"
    status: Literal["active", "expired", "revoked"] = "active"
    connected_at: float = Field(default_factory=_now)


class PendingApproval(BaseModel):
    id: str = Field(default_factory=_id)
    # Only the modules the build spec explicitly gates behind a verbal
    # yes/no (Section 3, extended to non-Gmail mailboxes) and Section 4.
    # Social posting is deliberately autonomous (Section 5, no per-post
    # approval) and real estate readiness is an automated compliance
    # check, not a human-approval workflow (Section 7) — see
    # shared/real_estate.py's ComplianceCheck instead.
    kind: Literal["gmail_send", "mailbox_send", "ads_mutate"]
    summary: str  # human-readable, what Jarvis will do if approved
    payload: dict  # opaque to the store; shared/actions.py interprets per-kind
    created_at: float = Field(default_factory=_now)
    status: Literal["pending", "approved", "rejected"] = "pending"
    resolved_at: float | None = None


class DynamicView(BaseModel):
    """A chart/table Jarvis generated on demand via the render_view tool
    (hermes-plugins/jarvis/tools_insights.py), not one of the spec's fixed
    panels. `data`'s shape depends on `kind` — validated by the tool
    handler before it ever reaches here, not by this model (kept loose so
    adding a new kind doesn't require touching this file); see
    shared/types.ts's DynamicView discriminated union for what the UI
    renders against.
    """
    id: str = Field(default_factory=_id)
    kind: Literal["bar", "line", "table", "stat_grid", "pie"]
    title: str
    data: dict
    created_at: float = Field(default_factory=_now)


class SharedState(BaseModel):
    jarvis_mode: JarvisMode = "idle"
    last_response: str = ""
    inbox_messages: list[InboxMessage] = Field(default_factory=list)
    ads_accounts: AdsAccounts = Field(default_factory=AdsAccounts)
    website: WebsiteStats = Field(default_factory=WebsiteStats)
    real_estate_deals: list[RealEstateDeal] = Field(default_factory=list)
    social_queue: list[SocialPost] = Field(default_factory=list)
    pending_approvals: list[PendingApproval] = Field(default_factory=list)
    dynamic_views: list[DynamicView] = Field(default_factory=list)
    expanded_panel: str | None = None
