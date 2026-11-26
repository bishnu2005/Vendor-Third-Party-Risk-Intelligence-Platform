// Typed client for the FastAPI backend. All data shown in the UI comes from here.
export const API_URL = (process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000").replace(/\/+$/, "");

export type RiskCategory = "compliance" | "financial" | "operational";
export type RiskTier = "Low" | "Medium" | "High" | "Critical";
export type ProfileValue = string | number | boolean | null;

export interface LatestAnalysis {
  id: string;
  score: number;
  risk_tier: RiskTier;
  analyzed_at: string;
}

export interface Vendor {
  id: string;
  name: string;
  industry: string;
  geography: string;
  profile_data: Record<string, ProfileValue>;
  created_at: string;
  is_demo: boolean;
  latest_analysis: LatestAnalysis | null;
}

export interface VendorInput {
  name: string;
  industry: string;
  geography: string;
  profile_data: Record<string, ProfileValue>;
}

export interface RiskEvent {
  id: string;
  vendor_id: string;
  source: string;
  event_text: string;
  category: RiskCategory | null;
  date_reported: string;
}

export interface RiskEventInput {
  source: string;
  event_text: string;
  category?: RiskCategory;
}

export interface DetectedSignal {
  category: RiskCategory;
  keyword_matched: string;
  context: string;
  evidence_start?: number | null;
  evidence_end?: number | null;
  event_id?: string | null;
  source?: string | null;
}

export interface Analysis {
  id: string;
  vendor_id: string;
  score: number;
  risk_tier: RiskTier;
  mitigation_areas: string[];
  detected_signals: DetectedSignal[];
  category_breakdown: Partial<Record<RiskCategory, number>>;
  events_analyzed: number;
  scoring_snapshot?: ScoringConfig | null;
  extractor_version?: string | null;
  llm_explanation: string | null;
  explanation_source?: "llm" | "deterministic_template" | null;
  llm_status: string | null;
  llm_model: string | null;
  llm_fallback_reason?: string | null;
  analyzed_at: string;
}

export interface AnalyticsSummary {
  total_analyzed: number;
  total_analyses: number;
  average_score: number;
  tier_distribution: Record<RiskTier, number>;
  signal_frequency: Record<RiskCategory, number>;
  keyword_frequency: Record<string, number>;
}

export interface ScoringConfig {
  version?: string;
  weights: Record<RiskCategory, number>;
  tier_thresholds: Record<RiskTier, number>;
  max_score: number;
  formula?: string;
}

export class ApiError extends Error {
  constructor(message: string, public status: number) {
    super(message);
  }
}

function describeError(status: number, body: unknown): string {
  const detail = (body as { detail?: unknown } | null)?.detail;
  if (typeof detail === "string") return detail;
  if (Array.isArray(detail) && detail.length) {
    return detail
      .map((d: { loc?: unknown[]; msg?: string }) => {
        const field = (d.loc || []).filter((p) => p !== "body").join(".");
        return field ? `${field}: ${d.msg}` : d.msg;
      })
      .join("; ");
  }
  return `Request failed (${status})`;
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  let res: Response;
  try {
    res = await fetch(`${API_URL}${path}`, {
      ...init,
      headers: { "Content-Type": "application/json", ...(init?.headers || {}) },
      cache: "no-store",
    });
  } catch {
    throw new ApiError(`Cannot reach the API at ${API_URL}. Is the backend running?`, 0);
  }
  if (res.status === 204) return undefined as T;
  const body = await res.json().catch(() => null);
  if (!res.ok) throw new ApiError(describeError(res.status, body), res.status);
  return body as T;
}

const json = (data: unknown) => JSON.stringify(data);

export const api = {
  listVendors: () => request<Vendor[]>("/vendors"),
  getVendor: (id: string) => request<Vendor>(`/vendors/${encodeURIComponent(id)}`),
  createVendor: (data: VendorInput) => request<Vendor>("/vendors", { method: "POST", body: json(data) }),
  updateVendor: (id: string, data: Partial<VendorInput>) =>
    request<Vendor>(`/vendors/${encodeURIComponent(id)}`, { method: "PUT", body: json(data) }),
  deleteVendor: (id: string) => request<void>(`/vendors/${encodeURIComponent(id)}`, { method: "DELETE" }),

  listRiskEvents: (id: string) => request<RiskEvent[]>(`/vendors/${encodeURIComponent(id)}/risk-events`),
  createRiskEvent: (id: string, data: RiskEventInput) =>
    request<RiskEvent>(`/vendors/${encodeURIComponent(id)}/risk-events`, { method: "POST", body: json(data) }),

  analyze: (id: string) => request<Analysis>(`/vendors/${encodeURIComponent(id)}/analyze`, { method: "POST" }),
  listAnalyses: (id: string) => request<Analysis[]>(`/vendors/${encodeURIComponent(id)}/analyses`),

  summary: () => request<AnalyticsSummary>("/analytics/summary"),
  scoringConfig: () => request<ScoringConfig>("/scoring/config"),
};
