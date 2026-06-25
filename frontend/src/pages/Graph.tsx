import { useQuery } from "@tanstack/react-query";
import { useEffect, useMemo, useState } from "react";
import { useSearchParams } from "react-router-dom";
import ReactFlow, {
  Background,
  BackgroundVariant,
  Controls,
  MiniMap,
  ReactFlowProvider,
  useEdgesState,
  useNodesState,
  useReactFlow,
  type Edge,
  type Node,
} from "reactflow";
import { AnimatePresence, motion } from "framer-motion";
import { ChevronDown, Search, X } from "lucide-react";
import { api } from "../lib/api";
import type { GraphData, GraphSummaryItem } from "../lib/types";
import { FaultNodeCard, type FaultNodeData } from "../components/graph/FaultNodeCard";
import { NodeDetailDrawer } from "../components/graph/NodeDetailDrawer";
import { ErrorState, Spinner } from "../components/ui";
import { NODE_TYPE_COLOR, NODE_TYPE_LABEL, shortDoc, VENDOR_TINT } from "../lib/utils";

const nodeTypes = { fault: FaultNodeCard };

const LEGEND = [
  { key: "problem", label: NODE_TYPE_LABEL.problem },
  { key: "sub_problem", label: NODE_TYPE_LABEL.sub_problem },
  { key: "solution_leaf", label: NODE_TYPE_LABEL.solution_leaf },
];

const pickDefault = (graphs: GraphSummaryItem[]) =>
  (graphs.find((g) => g.id !== "unified") ?? graphs[0]).id;

export default function Graph() {
  return (
    <ReactFlowProvider>
      <Studio />
    </ReactFlowProvider>
  );
}

function Studio() {
  const [params, setParams] = useSearchParams();
  const { data: graphs } = useQuery({ queryKey: ["graphs"], queryFn: api.graphs });
  const [graphId, setGraphId] = useState<string | null>(null);
  const [pendingFocus, setPendingFocus] = useState<string | null>(null);

  // Honor deep-links (?g=<graphId>&n=<nodeId>) from the command palette /
  // manuals grid, then clear the query so manual selection works freely.
  useEffect(() => {
    if (!graphs || !graphs.length) return;
    const g = params.get("g");
    const n = params.get("n");
    if (g || n) {
      if (g && graphs.some((x) => x.id === g)) setGraphId(g);
      else if (!graphId) setGraphId(pickDefault(graphs));
      if (n) setPendingFocus(n);
      setParams({}, { replace: true });
    } else if (!graphId) {
      setGraphId(pickDefault(graphs));
    }
  }, [graphs, params, graphId, setParams]);

  const { data, isLoading, error } = useQuery({
    queryKey: ["graph", graphId],
    queryFn: () => api.graph(graphId!),
    enabled: !!graphId,
  });

  return (
    <div className="relative h-full">
      <Toolbar graphs={graphs ?? []} graphId={graphId} onSelect={setGraphId} graphData={data} />
      {error && (
        <div className="grid h-full place-items-center p-6">
          <ErrorState message={(error as Error)?.message} />
        </div>
      )}
      {(isLoading || !graphId) && !error && (
        <div className="grid h-full place-items-center text-muted">
          <Spinner className="h-7 w-7" />
        </div>
      )}
      {data && !isLoading && (
        <Canvas
          key={graphId}
          data={data}
          initialFocus={pendingFocus}
          onFocused={() => setPendingFocus(null)}
        />
      )}
    </div>
  );
}

function Canvas({
  data,
  initialFocus,
  onFocused,
}: {
  data: GraphData;
  initialFocus?: string | null;
  onFocused?: () => void;
}) {
  const rf = useReactFlow();
  const [selected, setSelected] = useState<string | null>(null);

  const initialNodes = useMemo<Node<FaultNodeData>[]>(
    () =>
      data.nodes.map((n) => ({
        id: n.id,
        type: "fault",
        position: n.position,
        data: { ...n.data },
      })),
    [data]
  );

  const initialEdges = useMemo<Edge[]>(
    () =>
      data.edges.map((e) => ({
        id: e.id,
        source: e.source,
        target: e.target,
        type: "smoothstep",
        style: {
          stroke: e.kind === "solution" ? "#19875455" : "rgb(var(--border))",
          strokeWidth: 1.5,
        },
      })),
    [data]
  );

  const [nodes, setNodes, onNodesChange] = useNodesState(initialNodes);
  const [edges, , onEdgesChange] = useEdgesState(initialEdges);

  useEffect(() => {
    setNodes((nds) => nds.map((n) => ({ ...n, selected: n.id === selected })));
  }, [selected, setNodes]);

  const focus = (id: string) => {
    setSelected(id);
    const n = data.nodes.find((x) => x.id === id);
    if (n) rf.setCenter(n.position.x + 105, n.position.y + 40, { zoom: 1.1, duration: 700 });
  };

  // deep-link focus once reactflow has laid out
  useEffect(() => {
    if (!initialFocus) return;
    const n = data.nodes.find((x) => x.id === initialFocus);
    if (!n) return;
    const t = setTimeout(() => {
      setSelected(initialFocus);
      rf.setCenter(n.position.x + 105, n.position.y + 40, { zoom: 1.1, duration: 700 });
      onFocused?.();
    }, 350);
    return () => clearTimeout(t);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [initialFocus, data]);

  return (
    <div className="h-full">
      <ReactFlow
        nodes={nodes}
        edges={edges}
        onNodesChange={onNodesChange}
        onEdgesChange={onEdgesChange}
        nodeTypes={nodeTypes}
        onNodeClick={(_, n) => setSelected(n.id)}
        onPaneClick={() => setSelected(null)}
        fitView
        minZoom={0.05}
        maxZoom={2}
        proOptions={{ hideAttribution: true }}
        defaultEdgeOptions={{ type: "smoothstep" }}
      >
        <Background variant={BackgroundVariant.Dots} gap={28} size={1} color="rgb(var(--border))" />
        <Controls showInteractive={false} />
        <MiniMap
          pannable
          zoomable
          nodeColor={(n) => (n.data as FaultNodeData).color}
          maskColor="rgb(0 0 0 / 0.5)"
        />
      </ReactFlow>

      {/* Legend */}
      <div className="glass pointer-events-none absolute bottom-4 left-4 flex gap-3 rounded-xl px-3 py-2">
        {LEGEND.map((l) => (
          <span key={l.key} className="flex items-center gap-1.5 text-xs text-muted">
            <span className="h-2.5 w-2.5 rounded-full" style={{ background: NODE_TYPE_COLOR[l.key] }} />
            {l.label}
          </span>
        ))}
      </div>

      <AnimatePresence>
        {selected && (
          <NodeDetailDrawer
            key={selected}
            nodeId={selected}
            onClose={() => setSelected(null)}
            onNavigate={focus}
          />
        )}
      </AnimatePresence>

      <SearchBridge onFocus={focus} graphId={data.id} />
    </div>
  );
}

/** Lets the Toolbar's search (outside ReactFlowProvider consumer tree) focus a node. */
function SearchBridge({ onFocus, graphId }: { onFocus: (id: string) => void; graphId: string }) {
  useEffect(() => {
    const handler = (e: Event) => {
      const detail = (e as CustomEvent).detail;
      if (detail?.graphId === graphId && detail?.nodeId) onFocus(detail.nodeId);
    };
    window.addEventListener("fta-focus-node", handler);
    return () => window.removeEventListener("fta-focus-node", handler);
  }, [onFocus, graphId]);
  return null;
}

function Toolbar({
  graphs,
  graphId,
  onSelect,
  graphData,
}: {
  graphs: GraphSummaryItem[];
  graphId: string | null;
  onSelect: (id: string) => void;
  graphData?: GraphData;
}) {
  const [open, setOpen] = useState(false);
  const current = graphs.find((g) => g.id === graphId);

  return (
    <div className="pointer-events-none absolute left-4 right-4 top-4 z-10 flex items-start justify-between gap-3">
      <div className="pointer-events-auto relative">
        <button
          onClick={() => setOpen((o) => !o)}
          className="glass flex items-center gap-2 rounded-xl px-4 py-2.5 text-sm font-semibold text-fg"
        >
          <span
            className="h-2.5 w-2.5 rounded-full"
            style={{ background: VENDOR_TINT[current?.vendor ?? "ALL"] ?? "#94a3b8" }}
          />
          {current ? (current.id === "unified" ? "Unified graph" : shortDoc(current.id)) : "Select graph"}
          <span className="text-xs text-muted">· {current?.total_nodes ?? "—"} nodes</span>
          <ChevronDown className="h-4 w-4 text-muted" />
        </button>
        <AnimatePresence>
          {open && (
            <motion.div
              initial={{ opacity: 0, y: -8 }}
              animate={{ opacity: 1, y: 0 }}
              exit={{ opacity: 0, y: -8 }}
              className="glass-strong absolute mt-2 w-72 overflow-hidden rounded-xl p-1.5"
            >
              {graphs.map((g) => (
                <button
                  key={g.id}
                  onClick={() => {
                    onSelect(g.id);
                    setOpen(false);
                  }}
                  className={
                    "flex w-full items-center justify-between gap-2 rounded-lg px-3 py-2 text-left text-sm transition-colors " +
                    (g.id === graphId ? "bg-brand/15 text-fg" : "text-muted hover:bg-elevated hover:text-fg")
                  }
                >
                  <span className="flex items-center gap-2">
                    <span
                      className="h-2 w-2 rounded-full"
                      style={{ background: VENDOR_TINT[g.vendor ?? "ALL"] ?? "#94a3b8" }}
                    />
                    {g.id === "unified" ? "Unified graph" : shortDoc(g.id)}
                  </span>
                  <span className="text-xs opacity-70">{g.total_nodes}</span>
                </button>
              ))}
            </motion.div>
          )}
        </AnimatePresence>
      </div>

      {graphId && <SearchBox graphId={graphId} graphData={graphData} />}
    </div>
  );
}

function SearchBox({ graphId, graphData }: { graphId: string; graphData?: GraphData }) {
  const [q, setQ] = useState("");
  const { data: results, isFetching } = useQuery({
    queryKey: ["search", graphId, q],
    queryFn: () => api.searchGraph(graphId, q),
    enabled: q.trim().length >= 2,
  });

  const pick = (id: string) => {
    window.dispatchEvent(new CustomEvent("fta-focus-node", { detail: { graphId, nodeId: id } }));
    setQ("");
  };

  const presentIds = useMemo(() => new Set(graphData?.nodes.map((n) => n.id)), [graphData]);

  return (
    <div className="pointer-events-auto relative w-72">
      <div className="glass flex items-center gap-2 rounded-xl px-3 py-2.5">
        <Search className="h-4 w-4 text-muted" />
        <input
          value={q}
          onChange={(e) => setQ(e.target.value)}
          placeholder="Search nodes…"
          className="w-full bg-transparent text-sm text-fg outline-none placeholder:text-muted"
        />
        {q && (
          <button onClick={() => setQ("")} className="text-muted hover:text-fg">
            <X className="h-3.5 w-3.5" />
          </button>
        )}
      </div>
      <AnimatePresence>
        {q.trim().length >= 2 && (
          <motion.div
            initial={{ opacity: 0, y: -8 }}
            animate={{ opacity: 1, y: 0 }}
            exit={{ opacity: 0, y: -8 }}
            className="glass-strong absolute right-0 mt-2 max-h-80 w-80 overflow-y-auto rounded-xl p-1.5"
          >
            {isFetching && <div className="px-3 py-2 text-sm text-muted">Searching…</div>}
            {!isFetching && results && results.length === 0 && (
              <div className="px-3 py-2 text-sm text-muted">No matches</div>
            )}
            {results?.map((r: any) => (
              <button
                key={r.node_id}
                onClick={() => pick(r.node_id)}
                disabled={!presentIds.has(r.node_id)}
                className="flex w-full items-center gap-2 rounded-lg px-3 py-2 text-left text-sm text-fg/90 transition-colors hover:bg-elevated disabled:opacity-40"
              >
                <span className="h-2 w-2 shrink-0 rounded-full" style={{ background: NODE_TYPE_COLOR[r.node_type] }} />
                <span className="line-clamp-1">{r.title}</span>
              </button>
            ))}
          </motion.div>
        )}
      </AnimatePresence>
    </div>
  );
}
