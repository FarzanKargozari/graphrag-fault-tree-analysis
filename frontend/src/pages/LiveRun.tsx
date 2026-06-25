import { useQuery } from "@tanstack/react-query";
import { motion } from "framer-motion";
import {
  CartesianGrid,
  Line,
  LineChart,
  PolarAngleAxis,
  RadialBar,
  RadialBarChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import {
  Activity,
  CheckCircle2,
  CircuitBoard,
  GitMerge,
  Loader2,
  Network,
  ShieldCheck,
  Wrench,
} from "lucide-react";
import { api } from "../lib/api";
import { ErrorState, GlassPanel, SectionTitle, Skeleton } from "../components/ui";
import { VENDOR_TINT } from "../lib/utils";

const chartTooltip = {
  contentStyle: {
    background: "rgb(var(--elevated))",
    border: "1px solid rgb(var(--border))",
    borderRadius: 12,
    color: "rgb(var(--fg))",
    fontSize: 12,
  },
  itemStyle: { color: "rgb(var(--fg))" },
  labelStyle: { color: "rgb(var(--muted))" },
} as const;

function useHealthState() {
  const { isLoading, isError } = useQuery({
    queryKey: ["health"],
    queryFn: api.health,
    refetchInterval: 15_000,
    retry: false,
  });
  return isLoading ? "checking" : isError ? "offline" : "online";
}

export default function LiveRun() {
  const { data, isLoading, error } = useQuery({ queryKey: ["overview"], queryFn: api.overview });
  const health = useHealthState();

  if (isLoading)
    return (
      <div className="h-full space-y-6 overflow-y-auto p-6">
        <Skeleton className="h-28" />
        <Skeleton className="h-40" />
        <div className="grid gap-4 lg:grid-cols-2">
          <Skeleton className="h-64" />
          <Skeleton className="h-64" />
        </div>
      </div>
    );

  if (error || !data)
    return (
      <div className="p-6">
        <ErrorState message={(error as Error)?.message} />
      </div>
    );

  const t1 = data.eval.track1;
  const hitData = t1
    ? t1.k_values.map((k) => ({
        k: `@${k}`,
        ANN: Math.round((t1.ann_hit[String(k)] ?? 0) * 100),
        Rerank: Math.round((t1.rerank_hit[String(k)] ?? 0) * 100),
        Hier: Math.round((t1.hier_rerank_hit[String(k)] ?? 0) * 100),
      }))
    : [];
  const vendorHit = t1
    ? Object.entries(t1.vendor_hier_hit5).map(([v, s]) => ({
        vendor: v,
        hit: Math.round(s * 100),
        fill: VENDOR_TINT[v] ?? "#94a3b8",
      }))
    : [];

  const online = health === "online";
  const healthColor = online ? "rgb(var(--ok))" : health === "offline" ? "rgb(var(--danger))" : "rgb(var(--muted))";
  const healthLabel = online ? "All systems operational" : health === "offline" ? "Backend unreachable" : "Checking…";

  return (
    <div className="h-full space-y-6 overflow-y-auto p-6">
      {/* live system status */}
      <div className="glass relative overflow-hidden rounded-2xl p-5">
        <div
          className="pointer-events-none absolute -right-10 -top-10 h-32 w-32 rounded-full opacity-25 blur-2xl"
          style={{ background: healthColor }}
        />
        <div className="flex flex-wrap items-center justify-between gap-4">
          <div className="flex items-center gap-3">
            <span className="relative grid h-3 w-3 place-items-center">
              <span className="h-3 w-3 rounded-full" style={{ background: healthColor }} />
              {online && (
                <span className="absolute h-3 w-3 animate-live-pulse rounded-full" style={{ background: healthColor }} />
              )}
            </span>
            <div>
              <div className="text-base font-bold text-fg">{healthLabel}</div>
              <div className="font-mono text-[11px] text-muted">FastAPI · Qdrant · Cohere · /api/health</div>
            </div>
          </div>
          <div className="flex gap-3">
            <LiveTile icon={<Network className="h-4 w-4" />} label="Nodes" value={data.corpus.total_nodes} />
            <LiveTile icon={<Wrench className="h-4 w-4" />} label="Solutions" value={data.corpus.n_solutions} />
            <LiveTile icon={<ShieldCheck className="h-4 w-4" />} label="Manuals" value={data.corpus.n_manuals} />
          </div>
        </div>
      </div>

      {/* pipeline phases */}
      <GlassPanel className="p-5">
        <SectionTitle sub="phases 0–6 complete · phase 7 in progress">Pipeline status</SectionTitle>
        <div className="grid grid-cols-2 gap-2 sm:grid-cols-3 lg:grid-cols-4">
          {data.phases.map((p, i) => (
            <motion.div
              key={p.id}
              initial={{ opacity: 0, scale: 0.95 }}
              animate={{ opacity: 1, scale: 1 }}
              transition={{ delay: 0.04 * i }}
              className="flex items-center gap-3 rounded-xl border border-border/60 bg-elevated/30 p-3"
            >
              <div
                className={
                  "grid h-8 w-8 shrink-0 place-items-center rounded-lg " +
                  (p.status === "complete"
                    ? "bg-ok/15 text-ok"
                    : p.status === "in_progress"
                    ? "bg-brand/15 text-brand"
                    : "bg-elevated text-muted")
                }
              >
                {p.status === "complete" ? (
                  <CheckCircle2 className="h-4 w-4" />
                ) : p.status === "in_progress" ? (
                  <Loader2 className="h-4 w-4 animate-spin" />
                ) : (
                  <CircuitBoard className="h-4 w-4" />
                )}
              </div>
              <div className="min-w-0">
                <div className="truncate text-sm font-semibold text-fg">
                  <span className="text-muted">P{p.id}</span> {p.name}
                </div>
                <div className="truncate text-xs text-muted">{p.detail}</div>
              </div>
            </motion.div>
          ))}
        </div>
        {data.merge && (
          <div className="mt-4 flex flex-wrap items-center gap-2 rounded-xl bg-brand/10 px-4 py-2.5 text-sm text-fg/80">
            <GitMerge className="h-4 w-4 text-brand" />
            Cross-manual merge: <b>{data.merge.equivalence_classes}</b> equivalence clusters ·{" "}
            <b>{data.merge.nodes_enriched}</b> nodes enriched
          </div>
        )}
      </GlassPanel>

      {/* evaluation */}
      <div className="grid gap-4 lg:grid-cols-3">
        <GlassPanel className="p-5 lg:col-span-2">
          <SectionTitle sub="hit@k across the retrieval stack">Retrieval evaluation</SectionTitle>
          <div className="h-64">
            <ResponsiveContainer width="100%" height="100%">
              <LineChart data={hitData} margin={{ top: 8, right: 12, left: -16, bottom: 0 }}>
                <CartesianGrid stroke="rgb(var(--border) / 0.4)" strokeDasharray="3 3" vertical={false} />
                <XAxis dataKey="k" tick={{ fill: "rgb(var(--muted))", fontSize: 11 }} axisLine={false} tickLine={false} />
                <YAxis
                  domain={[0, 100]}
                  tick={{ fill: "rgb(var(--muted))", fontSize: 11 }}
                  axisLine={false}
                  tickLine={false}
                  unit="%"
                />
                <Tooltip {...chartTooltip} />
                <Line type="monotone" dataKey="ANN" stroke="rgb(var(--accent))" strokeWidth={2} dot={false} />
                <Line type="monotone" dataKey="Rerank" stroke="rgb(var(--brand-2))" strokeWidth={2} dot={false} />
                <Line type="monotone" dataKey="Hier" stroke="rgb(var(--ok))" strokeWidth={2.5} dot={{ r: 2 }} />
              </LineChart>
            </ResponsiveContainer>
          </div>
          <div className="mt-2 flex flex-wrap justify-center gap-4 text-xs text-muted">
            <Legend color="rgb(var(--accent))" label="ANN" />
            <Legend color="rgb(var(--brand-2))" label="Rerank" />
            <Legend color="rgb(var(--ok))" label="Hierarchical" />
          </div>
        </GlassPanel>

        <GlassPanel className="p-5">
          <SectionTitle sub="hier. hit@5 by vendor">Per-vendor quality</SectionTitle>
          <div className="h-56">
            <ResponsiveContainer width="100%" height="100%">
              <RadialBarChart data={vendorHit} innerRadius="25%" outerRadius="100%" startAngle={90} endAngle={-270}>
                <PolarAngleAxis type="number" domain={[0, 100]} tick={false} />
                <RadialBar background dataKey="hit" cornerRadius={8} />
                <Tooltip {...chartTooltip} />
              </RadialBarChart>
            </ResponsiveContainer>
          </div>
          <div className="flex flex-wrap justify-center gap-2">
            {vendorHit.map((v) => (
              <span key={v.vendor} className="flex items-center gap-1.5 text-xs text-muted">
                <span className="h-2.5 w-2.5 rounded-full" style={{ background: v.fill }} />
                {v.vendor} {v.hit}%
              </span>
            ))}
          </div>
        </GlassPanel>
      </div>

      {/* illustrative live feed */}
      <GlassPanel className="p-5">
        <div className="mb-4 flex items-center justify-between">
          <SectionTitle sub="real-time OCR streaming is not wired to a backend endpoint yet">
            Live OCR feed
          </SectionTitle>
          <span className="flex items-center gap-1.5 rounded-full border border-warn/40 bg-warn/10 px-2.5 py-1 text-[11px] font-semibold text-warn">
            <Activity className="h-3 w-3" /> Illustrative
          </span>
        </div>
        <div className="space-y-3">
          {SAMPLE_JOBS.map((j, i) => (
            <div key={j.name} className="rounded-xl border border-border bg-elevated/30 p-3">
              <div className="flex items-center justify-between text-sm">
                <span className="font-medium text-fg">{j.name}</span>
                <span className="font-mono text-xs text-muted">{j.pct}%</span>
              </div>
              <div className="mt-2 h-1.5 overflow-hidden rounded-full bg-elevated">
                <motion.div
                  className="h-full rounded-full bg-gradient-to-r from-brand to-accent"
                  initial={{ width: 0 }}
                  animate={{ width: `${j.pct}%` }}
                  transition={{ duration: 1, delay: i * 0.12, ease: [0.16, 1, 0.3, 1] }}
                />
              </div>
            </div>
          ))}
        </div>
      </GlassPanel>
    </div>
  );
}

const SAMPLE_JOBS = [
  { name: "AXIOM AX-D — page reconciliation", pct: 78 },
  { name: "Nova NV-OS — embedding refresh", pct: 54 },
  { name: "HELIOS controller — bbox alignment", pct: 92 },
];

function LiveTile({ icon, label, value }: { icon: React.ReactNode; label: string; value: number }) {
  return (
    <div className="rounded-xl border border-border bg-elevated/40 px-3 py-2 text-center">
      <div className="flex items-center justify-center gap-1.5 text-brand-2">{icon}</div>
      <div className="mt-1 text-lg font-bold text-fg">{value.toLocaleString()}</div>
      <div className="text-[10px] uppercase tracking-wider text-muted">{label}</div>
    </div>
  );
}

function Legend({ color, label }: { color: string; label: string }) {
  return (
    <span className="flex items-center gap-1.5">
      <span className="h-2.5 w-2.5 rounded-full" style={{ background: color }} />
      {label}
    </span>
  );
}
