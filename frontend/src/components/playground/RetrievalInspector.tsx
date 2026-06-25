import { useMutation } from "@tanstack/react-query";
import { motion } from "framer-motion";
import { Brain, Clock, FileSearch, Layers, Search, Sparkles, Zap } from "lucide-react";
import { useState } from "react";
import { api, ApiError } from "../../lib/api";
import type { RetrievalResult } from "../../lib/types";
import { Badge, EmptyState, ProbabilityBar, Spinner } from "../ui";
import { NODE_TYPE_COLOR, VENDOR_TINT } from "../../lib/utils";
import { SourceGroundingViewer } from "../source/SourceGroundingViewer";

export function RetrievalInspector({
  vendor,
  topK,
  topN,
  hyde,
}: {
  vendor: string | null;
  topK: number;
  topN: number;
  hyde: boolean;
}) {
  const [query, setQuery] = useState("");
  const [err, setErr] = useState<string | null>(null);
  const [sourceNodeId, setSourceNodeId] = useState<string | null>(null);

  const run = useMutation({
    mutationFn: (q: string) => {
      setErr(null);
      return api.retrieve({ query: q, vendor, top_k: topK, rerank_top_n: topN, hyde });
    },
    onError: (e) =>
      setErr(e instanceof ApiError ? e.message : "Retrieval failed — is Qdrant up and are Cohere keys live?"),
  });

  const result = run.data as RetrievalResult | undefined;

  const submit = () => {
    if (query.trim() && !run.isPending) run.mutate(query.trim());
  };

  return (
    <div className="flex h-full flex-col">
      <div className="border-b border-border p-3">
        <div className="flex items-center gap-2">
          <div className="flex flex-1 items-center gap-2 rounded-xl border border-border bg-elevated/40 px-3.5 py-2.5">
            <Search className="h-4 w-4 text-muted" />
            <input
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              onKeyDown={(e) => e.key === "Enter" && submit()}
              placeholder="Raw retrieval query (embed → ANN → rerank → expand)…"
              className="w-full bg-transparent text-sm text-fg outline-none placeholder:text-muted"
            />
          </div>
          <button
            onClick={submit}
            disabled={run.isPending || !query.trim()}
            className="rounded-xl bg-gradient-to-br from-brand to-accent px-4 py-2.5 text-sm font-semibold text-white shadow-glow transition-transform hover:scale-[1.03] disabled:opacity-40"
          >
            Retrieve
          </button>
        </div>
      </div>

      <div className="min-h-0 flex-1 overflow-y-auto p-4">
        {!result && !run.isPending && (
          <EmptyState
            icon={<Zap className="h-10 w-10" />}
            title="Inspect the retrieval pipeline"
            message="Runs the Phase 4 pipeline directly and shows ANN vs rerank scores plus the expanded sub-tree for each hit. Tune params on the right."
          />
        )}
        {run.isPending && (
          <div className="flex items-center gap-2 text-sm text-muted">
            <Spinner className="h-4 w-4" /> running pipeline…
          </div>
        )}
        {err && (
          <div className="rounded-xl border border-problem/30 bg-problem/10 px-3 py-2 text-sm text-problem">{err}</div>
        )}

        {result && (
          <div className="space-y-4">
            <div className="flex flex-wrap items-center gap-2 text-xs text-muted">
              <Badge color="#7c5cff">{result.specificity}</Badge>
              <span className="flex items-center gap-1">
                <Clock className="h-3.5 w-3.5" /> {result.elapsed_ms.toFixed(0)} ms
              </span>
              <span className="flex items-center gap-1">
                <Layers className="h-3.5 w-3.5" /> top_k {result.ann_top_k} · rerank {result.rerank_top_n}
              </span>
              <span>· {result.top_nodes.length} results</span>
            </div>

            {result.recalled && result.recalled.length > 0 && (
              <div className="flex flex-wrap items-center gap-2">
                <span className="flex items-center gap-1 text-xs text-muted">
                  <Brain className="h-3.5 w-3.5" />
                  Recalled from memory
                </span>
                {result.recalled.map((m, i) => (
                  <span
                    key={i}
                    className="max-w-[18rem] truncate rounded-full border border-border bg-elevated/50 px-2.5 py-0.5 text-[11px] text-muted"
                    title={m.memory}
                  >
                    {m.memory}
                  </span>
                ))}
              </div>
            )}

            {result.top_nodes.map((n, i) => {
              const color = NODE_TYPE_COLOR[n.node_type] ?? "#7c5cff";
              const exp = result.expanded.find((e) => e.root.node_id === n.node_id);
              return (
                <motion.div
                  key={n.node_id}
                  initial={{ opacity: 0, y: 10 }}
                  animate={{ opacity: 1, y: 0 }}
                  transition={{ delay: i * 0.05 }}
                  className="rounded-2xl border border-border bg-surface/60 p-4"
                >
                  <div className="flex items-start justify-between gap-3">
                    <div className="min-w-0 flex-1">
                      <div className="flex items-center gap-2">
                        <span className="grid h-6 w-6 place-items-center rounded-md bg-elevated text-xs font-bold text-muted">
                          {n.final_rank}
                        </span>
                        <span
                          className="rounded-full px-2 py-0.5 text-[11px] font-semibold"
                          style={{ background: `${VENDOR_TINT[n.vendor] ?? "#94a3b8"}22`, color: VENDOR_TINT[n.vendor] ?? "#94a3b8" }}
                        >
                          {n.vendor}
                        </span>
                        <h4 className="truncate text-sm font-semibold text-fg">{n.title}</h4>
                      </div>
                      {n.description && (
                        <p className="mt-1.5 line-clamp-2 text-xs text-muted">{n.description}</p>
                      )}
                    </div>
                    {n.n_evidence > 0 && (
                      <button
                        onClick={() => setSourceNodeId(n.node_id)}
                        className="flex shrink-0 items-center gap-1 rounded-lg border border-border px-2.5 py-1 text-[11px] text-muted transition-colors hover:border-brand/40 hover:text-brand"
                      >
                        <FileSearch className="h-3.5 w-3.5" />
                        Source · {n.n_evidence}
                      </button>
                    )}
                  </div>

                  <div className="mt-3 grid grid-cols-2 gap-3">
                    <ScoreBar label="ANN" value={n.ann_score} color="#22d3ee" />
                    <ScoreBar label="Rerank" value={n.rerank_score} color="#7c5cff" />
                  </div>

                  {exp && (exp.children.length > 0 || exp.solutions.length > 0 || exp.related.length > 0) && (
                    <div className="mt-3 flex flex-wrap gap-1.5 border-t border-border pt-3">
                      {exp.children.map((c: any) => (
                        <Chip key={c.node_id} color={NODE_TYPE_COLOR.sub_problem}>{c.title}</Chip>
                      ))}
                      {exp.solutions.map((c: any) => (
                        <Chip key={c.node_id} color={NODE_TYPE_COLOR.solution_leaf}>{c.title}</Chip>
                      ))}
                      {exp.related.map((c: any) => (
                        <Chip key={c.node_id} color="#22d3ee">↔ {c.title}</Chip>
                      ))}
                    </div>
                  )}
                </motion.div>
              );
            })}
          </div>
        )}
      </div>

      {sourceNodeId && (
        <SourceGroundingViewer nodeId={sourceNodeId} onClose={() => setSourceNodeId(null)} />
      )}
    </div>
  );
}

function ScoreBar({ label, value, color }: { label: string; value: number | null; color: string }) {
  return (
    <div>
      <div className="flex items-center justify-between text-[11px] text-muted">
        <span className="flex items-center gap-1">
          {label === "ANN" ? <Sparkles className="h-3 w-3" /> : <Zap className="h-3 w-3" />}
          {label}
        </span>
        <span className="font-mono font-semibold text-fg">{value == null ? "—" : value.toFixed(3)}</span>
      </div>
      <div className="mt-1">
        <ProbabilityBar value={value == null ? 0 : Math.max(0, Math.min(1, value))} color={color} />
      </div>
    </div>
  );
}

function Chip({ children, color }: { children: React.ReactNode; color: string }) {
  return (
    <span
      className="rounded-md px-2 py-1 text-[11px]"
      style={{ background: `${color}18`, color, border: `1px solid ${color}40` }}
    >
      {children}
    </span>
  );
}
