export interface ChartSpec {
  chart_type: "bar" | "line" | "area" | "pie" | "none";
  x_column: string | null;
  y_columns: string[];
  title: string | null;
}

export interface TabularData {
  columns: string[];
  rows: Array<Array<string | number | boolean | null>>;
}

export interface ChatResponse {
  request_id: string;
  session_id: string;
  status: "completed" | "clarification_required" | "rejected" | "error";
  answer: string;
  question: string | null;
  options: string[];
  sql: string | null;
  data: TabularData;
  chart: ChartSpec;
  metadata: Record<string, unknown>;
}

export interface KPIItem {
  name: string;
  display_name: string;
  description: string;
  format: string;
}

const API_BASE = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";

export async function sendChatMessage(params: {
  session_id: string;
  user_id: string;
  message: string;
}): Promise<ChatResponse> {
  const res = await fetch(`${API_BASE}/api/v1/chat`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(params),
  });
  if (!res.ok) {
    throw new Error(`API error (${res.status}): ${await res.text()}`);
  }
  return (await res.json()) as ChatResponse;
}

export async function fetchKpis(): Promise<KPIItem[]> {
  const res = await fetch(`${API_BASE}/api/v1/kpis`);
  if (!res.ok) {
    throw new Error(`Failed to load KPIs (${res.status})`);
  }
  const payload = (await res.json()) as { kpis: KPIItem[] };
  return payload.kpis;
}

export async function clearSession(sessionId: string, userId = "demo_user"): Promise<void> {
  const res = await fetch(
    `${API_BASE}/api/v1/sessions/${encodeURIComponent(sessionId)}?user_id=${encodeURIComponent(userId)}`,
    { method: "DELETE" },
  );
  if (!res.ok) {
    throw new Error(`Failed to reset session (${res.status})`);
  }
}
