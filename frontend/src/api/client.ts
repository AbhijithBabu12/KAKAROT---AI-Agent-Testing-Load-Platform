import { supabase } from "../lib/supabase";
import type {
  CampaignPlanResponse,
  CampaignRecord,
  CampaignReportResponse,
  CampaignResultsResponse,
  LLMObservabilityResponse,
  TargetConfig,
  TestAccountInput,
} from "../types/kakarot";

const API_BASE = import.meta.env.VITE_API_BASE_URL?.replace(/\/$/, "") ?? "";
const ENV_API_KEY = import.meta.env.VITE_API_KEY?.trim() ?? "";
const API_KEY_STORAGE = "kakarot_api_key";

export function getStoredApiKey(): string {
  if (typeof window !== "undefined") {
    const saved = window.localStorage.getItem(API_KEY_STORAGE)?.trim();
    if (saved) return saved;
  }
  return ENV_API_KEY;
}

export function setStoredApiKey(value: string): void {
  if (typeof window === "undefined") return;
  const trimmed = value.trim();
  if (trimmed) {
    window.localStorage.setItem(API_KEY_STORAGE, trimmed);
  } else {
    window.localStorage.removeItem(API_KEY_STORAGE);
  }
}

export class ApiError extends Error {
  status: number;

  constructor(message: string, status: number) {
    super(message);
    this.status = status;
  }
}

async function requestJson<T>(path: string, init?: RequestInit): Promise<T> {
  let bearerToken: string | null = null;
  if (supabase) {
    const { data } = await supabase.auth.getSession();
    bearerToken = data.session?.access_token ?? null;
  }
  const apiKey = bearerToken ? "" : getStoredApiKey();

  const response = await fetch(`${API_BASE}${path}`, {
    headers: {
      "Content-Type": "application/json",
      ...(bearerToken ? { Authorization: `Bearer ${bearerToken}` } : {}),
      ...(apiKey ? { "X-Kakarot-Key": apiKey } : {}),
      ...(init?.headers ?? {}),
    },
    ...init,
  });

  if (!response.ok) {
    let detail = `Request failed (${response.status})`;
    try {
      const data = await response.json();
      if (typeof data?.detail === "string") {
        detail = data.detail;
      } else if (Array.isArray(data?.detail) && data.detail[0]?.msg) {
        detail = data.detail[0].msg;
      }
    } catch {
      // Ignore parse failure and fall back to status text.
    }
    throw new ApiError(detail, response.status);
  }

  return (await response.json()) as T;
}

export const kakarotApi = {
  health: () =>
    requestJson<{
      status: string;
      application: string;
      environment: string;
      auth_mode?: "supabase" | "api_key" | "open";
    }>("/api/v1/health"),

  observability: () =>
    requestJson<LLMObservabilityResponse>("/api/v1/llm/providers/observability"),

  listCampaigns: () => requestJson<CampaignRecord[]>("/api/v1/campaigns"),

  getCampaign: (id: string) =>
    requestJson<CampaignRecord>(`/api/v1/campaigns/${id}`),

  deleteCampaign: (id: string) =>
    requestJson<{ campaign_id: string; deleted: boolean }>(
      `/api/v1/campaigns/${id}`,
      { method: "DELETE" }
    ),

  createCampaign: (payload: {
    name: string;
    target: TargetConfig;
    test_accounts?: TestAccountInput[];
  }) =>
    requestJson<CampaignRecord>("/api/v1/campaigns", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  startDiscovery: (id: string) =>
    requestJson<{ campaign_id: string; status: string; message: string }>(
      `/api/v1/campaigns/${id}/discover`,
      { method: "POST" }
    ),

  getPlan: (id: string) =>
    requestJson<CampaignPlanResponse>(`/api/v1/campaigns/${id}/plan`),

  approveCampaign: (
    id: string,
    payload: { approved: boolean; feedback?: string | null }
  ) =>
    requestJson<{
      campaign: CampaignRecord;
      status?: string;
      message?: string;
    }>(`/api/v1/campaigns/${id}/approve`, {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  retryCampaign: (id: string) =>
    requestJson<{
      campaign_id: string;
      status: string;
      retry_count: number;
      message: string;
    }>(`/api/v1/campaigns/${id}/retry`, { method: "POST" }),

  cancelCampaign: (id: string) =>
    requestJson<{ campaign: CampaignRecord; task_cancelled: boolean }>(
      `/api/v1/campaigns/${id}/cancel`,
      { method: "POST" }
    ),

  getResults: (id: string) =>
    requestJson<CampaignResultsResponse>(`/api/v1/campaigns/${id}/results`),

  getReport: (id: string) =>
    requestJson<CampaignReportResponse>(`/api/v1/campaigns/${id}/report`),
};
