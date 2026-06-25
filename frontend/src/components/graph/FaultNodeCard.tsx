import { Handle, Position, type NodeProps } from "reactflow";
import { memo } from "react";
import { cn } from "../../lib/utils";

export interface FaultNodeData {
  label: string;
  node_type: string;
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
  selected?: boolean;
  dimmed?: boolean;
}

function FaultNodeCardInner({ data, selected }: NodeProps<FaultNodeData>) {
  const isSolution = data.node_type === "solution_leaf";
  return (
    <div
      className={cn(
        "group relative w-[210px] rounded-xl border bg-surface/95 px-3 py-2.5 shadow-card backdrop-blur transition-all",
        selected ? "ring-2 ring-brand" : "hover:-translate-y-0.5",
        data.dimmed && "opacity-30"
      )}
      style={{ borderColor: `${data.color}66` }}
    >
      <Handle type="target" position={Position.Top} className="!h-1.5 !w-1.5 !border-0 !bg-border" />
      <span
        className="absolute left-0 top-0 h-full w-1 rounded-l-xl"
        style={{ background: data.color }}
      />
      <div className="flex items-center justify-between gap-2">
        <span
          className="rounded px-1.5 py-0.5 text-[9px] font-bold uppercase tracking-wide"
          style={{ background: `${data.color}22`, color: data.color }}
        >
          {data.vendor}
        </span>
        <span className="text-[10px] font-semibold text-muted">
          {Math.round(data.probability * 100)}%
        </span>
      </div>
      <div className="mt-1.5 line-clamp-2 text-[12px] font-semibold leading-snug text-fg">
        {data.label}
      </div>
      {!isSolution && (data.n_children > 0 || data.n_solutions > 0) && (
        <div className="mt-1.5 flex gap-2 text-[10px] text-muted">
          {data.n_children > 0 && <span>{data.n_children} causes</span>}
          {data.n_solutions > 0 && <span className="text-solution">{data.n_solutions} fixes</span>}
        </div>
      )}
      <Handle type="source" position={Position.Bottom} className="!h-1.5 !w-1.5 !border-0 !bg-border" />
    </div>
  );
}

export const FaultNodeCard = memo(FaultNodeCardInner);
