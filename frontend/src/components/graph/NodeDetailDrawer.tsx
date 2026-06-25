import { useQuery } from "@tanstack/react-query";
import { AnimatePresence, motion } from "framer-motion";
import { ArrowUpRight, FileSearch, Gauge, MapPin, Tag, X } from "lucide-react";
import { useState } from "react";
import { api } from "../../lib/api";
import type { NodeBrief } from "../../lib/types";
import { NodeTypeBadge, ProbabilityBar, Spinner } from "../ui";
import { NODE_TYPE_COLOR, VENDOR_TINT } from "../../lib/utils";
import { SourceGroundingViewer } from "../source/SourceGroundingViewer";

const SEVERITY_COLOR: Record<string, string> = {
  info: "#60a5fa",
  low: "#34d399",
  medium: "#fbbf24",
  high: "#fb923c",
  critical: "#f87171",
};

function RelList({
  title,
  items,
  onPick,
}: {
  title: string;
  items: NodeBrief[];
  onPick: (id: string) => void;
}) {
  if (!items.length) return null;
  return (
    <div>
      <div className="mb-1.5 text-xs font-semibold uppercase tracking-wider text-muted">{title}</div>
      <div className="flex flex-col gap-1.5">
        {items.map((n) => (
          <button
            key={n.node_id}
            onClick={() => onPick(n.node_id)}
            className="group flex items-center justify-between gap-2 rounded-lg border border-border bg-elevated/40 px-3 py-2 text-left text-sm text-fg/90 transition-colors hover:border-brand/50 hover:bg-brand/10"
          >
            <span className="flex items-center gap-2">
              <span className="h-2 w-2 rounded-full" style={{ background: NODE_TYPE_COLOR[n.node_type] }} />
              <span className="line-clamp-1">{n.title}</span>
            </span>
            <ArrowUpRight className="h-3.5 w-3.5 shrink-0 text-muted group-hover:text-brand" />
          </button>
        ))}
      </div>
    </div>
  );
}

export function NodeDetailDrawer({
  nodeId,
  onClose,
  onNavigate,
}: {
  nodeId: string;
  onClose: () => void;
  onNavigate: (id: string) => void;
}) {
  const { data, isLoading } = useQuery({
    queryKey: ["node", nodeId],
    queryFn: () => api.node(nodeId),
  });
  const [pdfOpen, setPdfOpen] = useState(false);

  return (
    <>
      <AnimatePresence>
        <motion.aside
          initial={{ x: 420, opacity: 0 }}
          animate={{ x: 0, opacity: 1 }}
          exit={{ x: 420, opacity: 0 }}
          transition={{ type: "spring", stiffness: 320, damping: 34 }}
          className="glass-strong absolute right-0 top-0 z-20 flex h-full w-[400px] max-w-[90vw] flex-col border-l border-border"
        >
          <div className="flex items-start justify-between gap-3 border-b border-border p-4">
            <div className="min-w-0">
              {data && (
                <div className="mb-1.5 flex items-center gap-2">
                  <NodeTypeBadge type={data.node_type} />
                  <span
                    className="rounded-full px-2 py-0.5 text-[11px] font-semibold"
                    style={{
                      background: `${VENDOR_TINT[data.vendor] ?? "#94a3b8"}22`,
                      color: VENDOR_TINT[data.vendor] ?? "#94a3b8",
                    }}
                  >
                    {data.vendor}
                  </span>
                </div>
              )}
              <h3 className="text-base font-bold leading-snug text-fg">
                {data?.title ?? "Loading…"}
              </h3>
            </div>
            <button onClick={onClose} className="rounded-lg p-1.5 text-muted hover:bg-elevated hover:text-fg">
              <X className="h-4 w-4" />
            </button>
          </div>

          {isLoading || !data ? (
            <div className="grid flex-1 place-items-center text-muted">
              <Spinner className="h-6 w-6" />
            </div>
          ) : (
            <div className="flex-1 space-y-5 overflow-y-auto p-4">
              {/* probability + severity */}
              <div className="grid grid-cols-2 gap-3">
                <div className="rounded-xl border border-border bg-elevated/40 p-3">
                  <div className="flex items-center gap-1.5 text-xs text-muted">
                    <Gauge className="h-3.5 w-3.5" /> Prior prob.
                  </div>
                  <div className="mt-1 text-lg font-bold text-fg">
                    {Math.round(data.prior_probability * 100)}%
                  </div>
                  <ProbabilityBar value={data.prior_probability} />
                </div>
                <div className="rounded-xl border border-border bg-elevated/40 p-3">
                  <div className="flex items-center gap-1.5 text-xs text-muted">
                    <Tag className="h-3.5 w-3.5" /> Severity
                  </div>
                  <div
                    className="mt-1 text-lg font-bold capitalize"
                    style={{ color: SEVERITY_COLOR[data.severity] ?? "#94a3b8" }}
                  >
                    {data.severity}
                  </div>
                </div>
              </div>

              {data.description && (
                <p className="text-sm leading-relaxed text-fg/85">{data.description}</p>
              )}

              <div className="flex items-center gap-2 text-xs text-muted">
                <MapPin className="h-3.5 w-3.5" />
                {data.machine}
                {data.subsystem ? ` · ${data.subsystem}` : ""}
              </div>

              {data.symptoms.length > 0 && (
                <div>
                  <div className="mb-1.5 text-xs font-semibold uppercase tracking-wider text-muted">
                    Symptoms
                  </div>
                  <div className="flex flex-wrap gap-1.5">
                    {data.symptoms.map((s, i) => (
                      <span key={i} className="rounded-full bg-elevated/60 px-2.5 py-1 text-xs text-fg/80">
                        {s}
                      </span>
                    ))}
                  </div>
                </div>
              )}

              {data.n_evidence > 0 && (
                <button
                  onClick={() => setPdfOpen(true)}
                  className="flex w-full items-center justify-center gap-2 rounded-xl bg-gradient-to-r from-brand to-accent px-4 py-2.5 text-sm font-semibold text-white shadow-glow transition-transform hover:scale-[1.02]"
                >
                  <FileSearch className="h-4 w-4" />
                  View source PDF ({data.n_evidence} region{data.n_evidence > 1 ? "s" : ""})
                </button>
              )}

              <RelList title="Sub-causes" items={data.children} onPick={onNavigate} />
              <RelList title="Solutions" items={data.solutions} onPick={onNavigate} />
              <RelList title="Cross-manual related" items={data.related} onPick={onNavigate} />

              <div className="pt-2 font-mono text-[10px] text-muted">{data.node_id}</div>
            </div>
          )}
        </motion.aside>
      </AnimatePresence>

      {pdfOpen && <SourceGroundingViewer nodeId={nodeId} onClose={() => setPdfOpen(false)} />}
    </>
  );
}
