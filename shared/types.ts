// Mirrors shared/models.py — kept in sync by hand. If you add/change a
// field in models.py, make the matching change here in the same commit.

export type JarvisMode = "idle" | "listening" | "thinking" | "speaking";

export interface InboxMessage {
  id: string;
  account_id: string;
  sender: string;
  subject: string;
  snippet: string;
  received_at: number;
  important: boolean;
  flag_reason: string | null;
  thread_id: string | null;
}

export interface AdsAccountMetrics {
  spend: number;
  conversions: number;
  ctr: number;
  cpa: number;
  trend: number[];
  updated_at: number;
}

export interface AdsAccounts {
  main: AdsAccountMetrics;
  brand: AdsAccountMetrics;
}

export interface WebsiteStats {
  visitors: number;
  orders: number;
  conversion_rate: number;
  trend: number[];
  updated_at: number;
}

export interface LegalFlags {
  liens: string[];
  open_mortgage_balance: number | null;
  tax_delinquency_amount: number | null;
  probate_status: string | null;
  code_violations: string[];
  zoning: string | null;
}

export type County = "Hernando" | "Pasco" | "Pinellas";
export type ComplianceStatus = "not_reviewed" | "compliant" | "needs_review" | "blocked";

export interface RealEstateDeal {
  id: string;
  address: string;
  county: County;
  owner_name: string | null;
  owner_contact: Record<string, unknown> | null;
  source: string;
  arv: number | null;
  repair_estimate: number | null;
  wholesale_fee: number;
  mao: number | null;
  spread: number | null;
  reasoning: string | null;
  legal: LegalFlags;
  compliance_status: ComplianceStatus;
  compliance_notes: string[];
  created_at: number;
}

export type SocialPlatform = "instagram" | "facebook" | "tiktok";

export interface SocialPost {
  id: string;
  platform: SocialPlatform;
  account_id: string;
  caption: string;
  media_ref: string | null;
  scheduled_at: number | null;
  posted_at: number | null;
  status: "queued" | "posted" | "failed";
  error: string | null;
}

export interface ConnectedAccount {
  platform: SocialPlatform;
  account_id: string;
  display_name: string | null;
  status: "active" | "expired" | "revoked";
  connected_at: number;
  // access_token is never sent to the UI.
}

export interface PendingApproval {
  id: string;
  kind: "gmail_send" | "mailbox_send" | "gmail_delete" | "mailbox_delete" | "ads_mutate";
  summary: string;
  payload: Record<string, unknown>;
  created_at: number;
  status: "pending" | "approved" | "rejected";
  resolved_at: number | null;
}

// Charts/tables Jarvis generates on demand via the render_view tool
// (hermes-plugins/jarvis/tools_insights.py). Shape validated server-side
// before it ever reaches the UI — this discriminated union just gives the
// renderer (ui/src/components/charts/) compile-time exhaustiveness.
export interface ChartSeries {
  label: string;
  values: number[];
}

export interface BarLineData {
  x_labels: string[];
  series: ChartSeries[];
}

export interface TableData {
  columns: string[];
  rows: (string | number)[][];
}

export interface StatItem {
  label: string;
  value: string;
}

export interface StatGridData {
  stats: StatItem[];
}

export interface PieSlice {
  label: string;
  value: number;
}

export interface PieData {
  slices: PieSlice[];
}

export type DynamicView =
  | { id: string; kind: "bar"; title: string; data: BarLineData; created_at: number }
  | { id: string; kind: "line"; title: string; data: BarLineData; created_at: number }
  | { id: string; kind: "table"; title: string; data: TableData; created_at: number }
  | { id: string; kind: "stat_grid"; title: string; data: StatGridData; created_at: number }
  | { id: string; kind: "pie"; title: string; data: PieData; created_at: number };

export interface SharedState {
  jarvis_mode: JarvisMode;
  last_response: string;
  inbox_messages: InboxMessage[];
  ads_accounts: AdsAccounts;
  website: WebsiteStats;
  real_estate_deals: RealEstateDeal[];
  social_queue: SocialPost[];
  pending_approvals: PendingApproval[];
  dynamic_views: DynamicView[];
  expanded_panel: string | null;
}

// Bridge WebSocket message envelope (see bridge/jarvis_bridge/ws.py)
export type BridgeEvent =
  | { type: "state_snapshot"; state: SharedState }
  | { type: "jarvis_mode"; mode: JarvisMode }
  | { type: "assistant_delta"; text_delta: string }
  | { type: "response_final"; text: string }
  | { type: "tool_started"; tool: string }
  | { type: "tool_completed"; tool: string }
  | { type: "state_patch"; patch: Partial<SharedState> };
