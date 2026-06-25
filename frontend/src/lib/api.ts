import type {
  GraphData,
  GraphSummaryItem,
  NodeDetail,
  NodePdf,
  Overview,
  RetrievalResult,
  SessionState,
} from "./types";

const BASE = "/api";

export class ApiError extends Error {
  status: number;
  constructor(status: number, message: string) {
    super(message);
    this.status = status;
  }
}

async function req<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`${BASE}${path}`, {
    headers: { "Content-Type": "application/json" },
    ...init,
  });
  if (!res.ok) {
    let detail = res.statusText;
    try {
      const body = await res.json();
      detail = body.detail ?? detail;
    } catch {
      /* ignore */
    }
    throw new ApiError(res.status, detail);
  }
  return res.json() as Promise<T>;
}

export const api = {
  health: () => req<{ status: string }>("/health"),
  overview: () => req<Overview>("/overview"),
  graphs: () => req<GraphSummaryItem[]>("/graphs"),
  graph: (id: string) => req<GraphData>(`/graphs/${encodeURIComponent(id)}`),
  searchGraph: (id: string, q: string) =>
    req<any[]>(`/graphs/${encodeURIComponent(id)}/search?q=${encodeURIComponent(q)}`),
  node: (id: string) => req<NodeDetail>(`/nodes/${encodeURIComponent(id)}`),
  nodePdf: (id: string) => req<NodePdf>(`/nodes/${encodeURIComponent(id)}/pdf`),

  newSession: (vendor: string | null) =>
    req<{ thread_id: string; vendor: string | null }>("/session", {
      method: "POST",
      body: JSON.stringify({ vendor }),
    }),
  sendMessage: (threadId: string, text: string, vendor: string | null) =>
    req<SessionState>(`/session/${threadId}/message`, {
      method: "POST",
      body: JSON.stringify({ text, vendor }),
    }),
  getSession: (threadId: string) => req<SessionState>(`/session/${threadId}`),

  retrieve: (body: {
    query: string;
    vendor: string | null;
    top_k: number;
    rerank_top_n: number;
    hyde: boolean;
  }) =>
    req<RetrievalResult>("/retrieve", {
      method: "POST",
      body: JSON.stringify(body),
    }),
};
