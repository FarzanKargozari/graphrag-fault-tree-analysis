export function cn(...parts: (string | false | null | undefined)[]): string {
  return parts.filter(Boolean).join(" ");
}

export const NODE_TYPE_COLOR: Record<string, string> = {
  root: "#6c757d",
  problem: "#dc3545",
  sub_problem: "#fd7e14",
  solution_leaf: "#198754",
};

export const NODE_TYPE_LABEL: Record<string, string> = {
  root: "Root",
  problem: "Problem",
  sub_problem: "Sub-problem",
  solution_leaf: "Solution",
};

export const VENDOR_TINT: Record<string, string> = {
  AXIOM: "#60a5fa",
  HELIOS: "#f472b6",
  Nova: "#34d399",
  VERTEX: "#fbbf24",
  ORION: "#a78bfa",
  ALL: "#94a3b8",
};

export function pct(v: number, digits = 0): string {
  return `${(v * 100).toFixed(digits)}%`;
}

export function fmtNum(v: number | null | undefined): string {
  if (v == null) return "—";
  return v.toLocaleString();
}

export function shortDoc(id: string): string {
  return id
    .replace(/_/g, " ")
    .replace(/\b(operator|user|manual|trouble shooting|guides|rev\d+|operators)\b/gi, "")
    .replace(/\s+/g, " ")
    .trim();
}
