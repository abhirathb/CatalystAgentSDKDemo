import {
  CreateSessionRequest,
  CreateSessionResponse,
  SessionSummary,
  SessionDetail,
  Message,
  UsageResponse,
  CheckoutResponse,
  PortalResponse,
} from "@/app/types";

const API_URL = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";

async function getAuthHeader(): Promise<Record<string, string>> {
  // Token is stored in localStorage after login (set by Supabase client)
  if (typeof window === "undefined") return {};
  const { createClient } = await import("@/lib/supabase/client");
  const supabase = createClient();
  const {
    data: { session },
  } = await supabase.auth.getSession();
  if (!session) return {};
  return { Authorization: `Bearer ${session.access_token}` };
}

async function apiFetch<T>(
  path: string,
  options: RequestInit = {}
): Promise<T> {
  const authHeader = await getAuthHeader();
  const res = await fetch(`${API_URL}${path}`, {
    ...options,
    headers: {
      "Content-Type": "application/json",
      ...authHeader,
      ...(options.headers ?? {}),
    },
  });
  if (!res.ok) {
    const text = await res.text();
    throw new Error(`API ${path} failed ${res.status}: ${text}`);
  }
  return res.json() as Promise<T>;
}

// === Sessions ===

export function createSession(
  req: CreateSessionRequest
): Promise<CreateSessionResponse> {
  return apiFetch<CreateSessionResponse>("/api/sessions", {
    method: "POST",
    body: JSON.stringify(req),
  });
}

export function listSessions(): Promise<SessionSummary[]> {
  return apiFetch<SessionSummary[]>("/api/sessions");
}

export function getSession(id: string): Promise<SessionDetail> {
  return apiFetch<SessionDetail>(`/api/sessions/${id}`);
}

export function deleteSession(id: string): Promise<void> {
  return apiFetch<void>(`/api/sessions/${id}`, { method: "DELETE" });
}

// === Messages ===

export function listMessages(sessionId: string): Promise<Message[]> {
  return apiFetch<Message[]>(`/api/sessions/${sessionId}/messages`);
}

// === Billing ===

export function getBillingUsage(): Promise<UsageResponse> {
  return apiFetch<UsageResponse>("/api/billing/usage");
}

export function createCheckoutSession(): Promise<CheckoutResponse> {
  return apiFetch<CheckoutResponse>("/api/billing/checkout", {
    method: "POST",
  });
}

export function createPortalSession(): Promise<PortalResponse> {
  return apiFetch<PortalResponse>("/api/billing/portal", { method: "POST" });
}
