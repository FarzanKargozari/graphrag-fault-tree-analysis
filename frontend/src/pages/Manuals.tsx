import { useQuery } from "@tanstack/react-query";
import { motion } from "framer-motion";
import { useNavigate } from "react-router-dom";
import {
  Bar,
  BarChart,
  Cell,
  Pie,
  PieChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { ArrowUpRight, BookOpen, FileText, Layers, Network, Target } from "lucide-react";
import { api } from "../lib/api";
import type { GraphSummaryItem, Overview as OverviewT } from "../lib/types";
import { Card } from "../components/Card";
import { ErrorState, GlassPanel, MetricCard, SectionTitle, Skeleton } from "../components/ui";
import { staggerContainer, staggerItem } from "../lib/motion";
import { NODE_TYPE_COLOR, NODE_TYPE_LABEL, shortDoc, VENDOR_TINT } from "../lib/utils";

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

export default function Manuals() {
  const { data, isLoading, error } = useQuery({ queryKey: ["overview"], queryFn: api.overview });

  if (isLoading) return <LoadingState />;
  if (error || !data)
    return (
      <div className="p-6">
        <ErrorState message={(error as Error)?.message} />
      </div>
    );

  return <Loaded data={data} />;
}

function LoadingState() {
  return (
    <div className="h-full space-y-6 overflow-y-auto p-6">
      <div className="grid grid-cols-2 gap-4 lg:grid-cols-4">
        {Array.from({ length: 4 }).map((_, i) => (
          <Skeleton key={i} className="h-28" />
        ))}
      </div>
      <div className="grid gap-4 lg:grid-cols-3">
        <Skeleton className="h-72 lg:col-span-2" />
        <Skeleton className="h-72" />
      </div>
      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-3">
        {Array.from({ length: 6 }).map((_, i) => (
          <Skeleton key={i} className="h-36" />
        ))}
      </div>
    </div>
  );
}

function Loaded({ data }: { data: OverviewT }) {
  const c = data.corpus;
  const t1 = data.eval.track1;
  const hier5 = t1 ? t1.hier_rerank_hit["5"] : null;

  const nodesPerManual = data.manuals.map((m) => ({
    name: shortDoc(m.id).slice(0, 16),
    nodes: m.total_nodes,
    vendor: m.vendor ?? "ALL",
  }));

  const typeData = Object.entries(c.by_type)
    .filter(([, v]) => (v ?? 0) > 0)
    .map(([k, v]) => ({ name: NODE_TYPE_LABEL[k] ?? k, key: k, value: v as number }));

  return (
    <div className="h-full space-y-6 overflow-y-auto p-6">
      {/* metric hero */}
      <motion.div
        variants={staggerContainer}
        initial="initial"
        animate="animate"
        className="grid grid-cols-2 gap-4 lg:grid-cols-4"
      >
        <motion.div variants={staggerItem}>
          <MetricCard label="Manuals" value={c.n_manuals} icon={<BookOpen className="h-4 w-4" />} hint="vendor sources" />
        </motion.div>
        <motion.div variants={staggerItem}>
          <MetricCard
            label="Pages OCR'd"
            value={c.total_pages}
            icon={<FileText className="h-4 w-4" />}
            accent="var(--accent)"
            hint="full bbox provenance"
          />
        </motion.div>
        <motion.div variants={staggerItem}>
          <MetricCard
            label="Fault Nodes"
            value={c.total_nodes}
            icon={<Network className="h-4 w-4" />}
            accent="var(--brand-2)"
            hint={`${c.n_solutions ?? 0} solutions`}
          />
        </motion.div>
        <motion.div variants={staggerItem}>
          <MetricCard
            label="Hit@5 (hier.)"
            value={(hier5 ?? 0) * 100}
            suffix="%"
            icon={<Target className="h-4 w-4" />}
            accent="var(--ok)"
            hint="retrieval eval"
          />
        </motion.div>
      </motion.div>

      {/* charts */}
      <div className="grid gap-4 lg:grid-cols-3">
        <GlassPanel className="p-5 lg:col-span-2">
          <SectionTitle sub="fault nodes extracted per source manual">Corpus breakdown</SectionTitle>
          <div className="h-64">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={nodesPerManual} margin={{ top: 8, right: 8, left: -16, bottom: 0 }}>
                <XAxis
                  dataKey="name"
                  tick={{ fill: "rgb(var(--muted))", fontSize: 11 }}
                  axisLine={false}
                  tickLine={false}
                  interval={0}
                  angle={-12}
                  textAnchor="end"
                  height={48}
                />
                <YAxis tick={{ fill: "rgb(var(--muted))", fontSize: 11 }} axisLine={false} tickLine={false} />
                <Tooltip {...chartTooltip} cursor={{ fill: "rgb(var(--brand) / 0.08)" }} />
                <Bar dataKey="nodes" radius={[6, 6, 0, 0]}>
                  {nodesPerManual.map((d, i) => (
                    <Cell key={i} fill={VENDOR_TINT[d.vendor] ?? "rgb(var(--brand))"} />
                  ))}
                </Bar>
              </BarChart>
            </ResponsiveContainer>
          </div>
        </GlassPanel>

        <GlassPanel className="p-5">
          <SectionTitle sub="node type distribution">Graph composition</SectionTitle>
          <div className="h-64">
            <ResponsiveContainer width="100%" height="100%">
              <PieChart>
                <Pie data={typeData} dataKey="value" nameKey="name" innerRadius={52} outerRadius={84} paddingAngle={3} stroke="none">
                  {typeData.map((d) => (
                    <Cell key={d.key} fill={NODE_TYPE_COLOR[d.key] ?? "#6c757d"} />
                  ))}
                </Pie>
                <Tooltip {...chartTooltip} />
              </PieChart>
            </ResponsiveContainer>
          </div>
          <div className="mt-2 flex flex-wrap justify-center gap-3">
            {typeData.map((d) => (
              <span key={d.key} className="flex items-center gap-1.5 text-xs text-muted">
                <span className="h-2.5 w-2.5 rounded-full" style={{ background: NODE_TYPE_COLOR[d.key] }} />
                {d.name} · {d.value}
              </span>
            ))}
          </div>
        </GlassPanel>
      </div>

      {/* manuals grid */}
      <div>
        <SectionTitle sub="click a manual to open its fault-graph">Indexed manuals</SectionTitle>
        <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-3">
          {data.manuals.map((m, i) => (
            <ManualCard key={m.id} m={m} delay={i * 0.04} />
          ))}
        </div>
      </div>
    </div>
  );
}

function ManualCard({ m, delay }: { m: GraphSummaryItem; delay: number }) {
  const navigate = useNavigate();
  const tint = VENDOR_TINT[m.vendor ?? "ALL"] ?? "#94a3b8";
  const types: Array<[string, number]> = [
    ["problem", m.by_type.problem ?? 0],
    ["sub_problem", m.by_type.sub_problem ?? 0],
    ["solution_leaf", m.by_type.solution_leaf ?? 0],
  ];

  return (
    <Card delay={delay} accent={`${tint}55`} onClick={() => navigate(`/graph?g=${encodeURIComponent(m.id)}`)} className="p-5">
      <div className="flex items-start justify-between gap-2">
        <span
          className="rounded-full px-2 py-0.5 text-[11px] font-semibold"
          style={{ background: `${tint}22`, color: tint, border: `1px solid ${tint}55` }}
        >
          {m.vendor ?? "ALL"}
        </span>
        <ArrowUpRight className="h-4 w-4 text-muted transition-colors group-hover:text-brand-2" />
      </div>

      <div className="mt-3 line-clamp-2 text-sm font-bold text-fg">{shortDoc(m.id)}</div>
      <div className="mt-1 flex flex-wrap items-center gap-x-3 gap-y-1 text-xs text-muted">
        {m.machine && <span>{m.machine}</span>}
        {m.doc_type && <span className="capitalize">{m.doc_type}</span>}
        {m.pages != null && (
          <span className="flex items-center gap-1">
            <FileText className="h-3 w-3" /> {m.pages}p
          </span>
        )}
      </div>

      <div className="mt-4 flex items-center justify-between">
        <span className="flex items-center gap-1.5 text-sm font-bold text-fg">
          <Layers className="h-3.5 w-3.5 text-brand-2" /> {m.total_nodes}
          <span className="text-xs font-normal text-muted">nodes</span>
        </span>
        <span className="flex items-center gap-2">
          {types.map(([k, n]) => (
            <span key={k} className="flex items-center gap-1 text-[11px] text-muted" title={NODE_TYPE_LABEL[k]}>
              <span className="h-2 w-2 rounded-full" style={{ background: NODE_TYPE_COLOR[k] }} />
              {n}
            </span>
          ))}
        </span>
      </div>
    </Card>
  );
}
