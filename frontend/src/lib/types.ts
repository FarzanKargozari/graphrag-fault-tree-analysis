// Mirror of the FastAPI response shapes (src/gfta/dashboard).

export type NodeTypeStr = "root" | "problem" | "sub_problem" | "solution_leaf";

export interface ByType {
  problem?: number;
  sub_problem?: number;
  solution_leaf?: number;
  root?: number;
}

export interface GraphSummaryItem {
  id: string;
  vendor: string | null;
  machine: string | null;
  doc_type: string | null;
  pages: number | null;
  total_nodes: number;
  by_type: ByType;
}

export interface Phase {
  id: string;
  name: string;
  detail: string;
  status: "complete" | "in_progress" | "planned";
}

export interface Track1 {
  n_queries: number;
  k_values: number[];
  ann_hit: Record<string, number>;
  rerank_hit: Record<string, number>;
  hier_rerank_hit: Record<string, number>;
  vendor_hier_hit5: Record<string, number>;
  vendor_rerank_hit5: Record<string, number>;
  vendor_ann_hit5: Record<string, number>;
}

export interface Overview {
  corpus: {
    n_manuals: number;
    total_pages: number;
    total_nodes: number;
    n_solutions: number;
    n_problems: number;
    n_sub_problems: number;
    by_type: ByType;
  };
  manuals: GraphSummaryItem[];
  eval: { track1: Track1 | null; ragas: any | null };
  merge: { total_nodes: number; equivalence_classes: number; nodes_enriched: number } | null;
  phases: Phase[];
}

export interface RFNode {
  id: string;
  position: { x: number; y: number };
  data: {
    label: string;
    node_type: NodeTypeStr;
    vendor: string;
    machine: string;
    probability: number;
    severity: string;
    depth: number;
    color: string;
    has_children: boolean;
    n_children: number;
    n_solutions: number;
    n_related: number;
  };
}

export interface RFEdge {
  id: string;
  source: string;
  target: string;
  kind: "child" | "solution";
}

export interface GraphData {
  id: string;
  summary: Record<string, any>;
  nodes: RFNode[];
  edges: RFEdge[];
}

export interface NodeBrief {
  node_id: string;
  title: string;
  node_type: NodeTypeStr;
  vendor: string;
  machine: string;
  depth: number;
}

export interface EvidenceSpan {
  source_document_id: string;
  page: number;
  section: string | null;
  text_snippet: string;
}

export interface NodeDetail {
  node_id: string;
  title: string;
  description: string;
  node_type: NodeTypeStr;
  depth: number;
  severity: string;
  prior_probability: number;
  confidence: number;
  symptoms: string[];
  keywords: string[];
  context_path: string[];
  vendor: string;
  machine: string;
  subsystem: string | null;
  source_document_id: string;
  parent_id: string | null;
  children: NodeBrief[];
  solutions: NodeBrief[];
  related: NodeBrief[];
  evidence: EvidenceSpan[];
  n_evidence: number;
}

export interface Region {
  bbox: number[] | null;
  text: string;
  role: string | null;
  norm?: { x: number; y: number; w: number; h: number };
}

export interface PdfPage {
  source_document_id: string;
  page: number;
  section: string | null;
  text_snippet: string;
  image_url: string | null;
  image_size: { width: number | null; height: number | null };
  regions: Region[];
}

export interface NodePdf {
  node_id: string;
  title: string;
  pages: PdfPage[];
}

export interface RecalledMemory {
  memory: string;
  score: number;
}

export interface OptionItem {
  node_id: string;
  title: string;
  probability: number;
  node_type: string;
  vendor: string;
  machine: string;
  description: string;
  has_children: boolean;
  n_evidence: number;
}

export interface PathEntry {
  node_id: string;
  title: string;
}

export interface ChatMessage {
  role: "user" | "assistant" | "system";
  content: string;
}

export interface SessionState {
  messages: ChatMessage[];
  current_options: OptionItem[];
  main_path: PathEntry[];
  branches: Record<string, PathEntry[]>;
  active_branch: string;
  mode: "A" | "B";
  top_confidence: number;
  vendor_filter: string | null;
  recalled?: RecalledMemory[];
  answer_node_id?: string | null;
}

export interface RetrievedNode extends NodeBrief {
  description: string;
  prior_probability: number;
  ann_score: number;
  rerank_score: number | null;
  final_rank: number;
  n_evidence: number;
}

export interface ExpandedContext {
  root: NodeBrief & { description: string; prior_probability: number };
  children: any[];
  solutions: any[];
  related: any[];
}

export interface RetrievalResult {
  query: string;
  specificity: string;
  elapsed_ms: number;
  ann_top_k: number;
  rerank_top_n: number;
  top_nodes: RetrievedNode[];
  expanded: ExpandedContext[];
  recalled?: RecalledMemory[];
}

export const VENDORS = ["AXIOM", "HELIOS", "Nova", "VERTEX", "ORION"] as const;
