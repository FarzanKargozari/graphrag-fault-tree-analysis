import { useMutation } from "@tanstack/react-query";
import { AnimatePresence, motion } from "framer-motion";
import { Brain, FileSearch, GitBranch, RotateCcw, Send, Sparkles, User, Workflow } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { api, ApiError } from "../../lib/api";
import type { SessionState } from "../../lib/types";
import { Badge, EmptyState, ProbabilityBar, Spinner } from "../ui";
import { NODE_TYPE_COLOR, VENDOR_TINT } from "../../lib/utils";
import { SourceGroundingViewer } from "../source/SourceGroundingViewer";

/** Number replies and "fork N" continue the current diagnosis; anything else is
 *  a brand-new free-text fault that should start a fresh session. */
const isContinuation = (t: string) => /^\d+$/.test(t.trim()) || /^fork\s+\d+/i.test(t.trim());

const SUGGESTIONS = [
  "robot arm not moving",
  "SV-001 alarm axis 1 overcurrent",
  "hydraulic pressure dropping during operation",
  "heating sensor fault on assembly line",
];

export function ChatPanel({ vendor }: { vendor: string | null }) {
  const [threadId, setThreadId] = useState<string | null>(null);
  const [state, setState] = useState<SessionState | null>(null);
  const [input, setInput] = useState("");
  const [err, setErr] = useState<string | null>(null);
  const [sourceNodeId, setSourceNodeId] = useState<string | null>(null);
  const scrollRef = useRef<HTMLDivElement>(null);

  const send = useMutation({
    mutationFn: async (vars: { text: string; forceNew: boolean }) => {
      setErr(null);
      let tid = vars.forceNew ? null : threadId;
      if (!tid) {
        const s = await api.newSession(vendor);
        tid = s.thread_id;
        setThreadId(tid);
      }
      return api.sendMessage(tid, vars.text, vendor);
    },
    onSuccess: (s) => setState(s),
    onError: (e) =>
      setErr(e instanceof ApiError ? e.message : "Request failed — is Qdrant up and are Cohere keys live?"),
  });

  useEffect(() => {
    scrollRef.current?.scrollTo({ top: scrollRef.current.scrollHeight, behavior: "smooth" });
  }, [state, send.isPending]);

  const submit = (text: string) => {
    if (!text.trim() || send.isPending) return;
    // A brand-new free-text fault (not a number / "fork N") starts a fresh
    // session: clear the transcript, breadcrumb and options immediately.
    const forceNew = !!state && !isContinuation(text);
    if (forceNew) setState(null);
    setInput("");
    send.mutate({ text: text.trim(), forceNew });
  };

  const reset = () => {
    setThreadId(null);
    setState(null);
    setErr(null);
  };

  const options = state?.current_options ?? [];

  return (
    <div className="flex h-full flex-col">
      {/* path + mode header */}
      {state && (state.main_path.length > 0 || state.mode) && (
        <div className="flex flex-wrap items-center gap-2 border-b border-border px-4 py-2.5">
          <Workflow className="h-3.5 w-3.5 text-brand" />
          {state.main_path.length === 0 && <span className="text-xs text-muted">root</span>}
          {state.main_path.map((p, i) => (
            <span key={p.node_id} className="flex items-center gap-2 text-xs text-fg/80">
              {i > 0 && <span className="text-muted">›</span>}
              {p.title}
            </span>
          ))}
          <span className="ml-auto flex items-center gap-2">
            {state.answer_node_id && (
              <button
                onClick={() => setSourceNodeId(state.answer_node_id!)}
                className="flex items-center gap-1 rounded-lg border border-border px-2 py-0.5 text-[11px] text-muted transition-colors hover:border-accent/50 hover:text-accent"
                title="View source evidence for this answer"
              >
                <FileSearch className="h-3 w-3" /> View source
              </button>
            )}
            <Badge color={state.mode === "B" ? "#34d399" : "#7c5cff"}>
              {state.mode === "B" ? "Mode B · auto-answer" : "Mode A · interactive"}
            </Badge>
            <button onClick={reset} className="rounded-lg p-1 text-muted hover:bg-elevated hover:text-fg" title="New session">
              <RotateCcw className="h-3.5 w-3.5" />
            </button>
          </span>
        </div>
      )}

      {/* recalled-from-memory chip row */}
      {state?.recalled && state.recalled.length > 0 && (
        <div className="flex flex-wrap items-center gap-2 border-b border-border bg-elevated/10 px-4 py-1.5">
          <span className="flex shrink-0 items-center gap-1.5 text-[11px] text-muted">
            <Brain className="h-3 w-3 text-accent" /> Recalled from memory
          </span>
          {state.recalled.map((r, i) => (
            <span
              key={i}
              className="max-w-[14rem] truncate rounded-full border border-border bg-surface/50 px-2 py-0.5 text-[10px] text-muted"
              title={r.memory}
            >
              {r.memory}
            </span>
          ))}
        </div>
      )}

      {Object.keys(state?.branches ?? {}).length > 0 && (
        <div className="flex flex-wrap gap-2 border-b border-border bg-elevated/20 px-4 py-2">
          {Object.entries(state!.branches).map(([bid, path]) => (
            <span
              key={bid}
              className="flex items-center gap-1.5 rounded-full border border-border bg-surface/60 px-2.5 py-1 text-xs text-muted"
            >
              <GitBranch className="h-3 w-3 text-accent" />
              {path.map((p) => p.title).join(" › ") || bid}
            </span>
          ))}
        </div>
      )}

      {/* transcript */}
      <div ref={scrollRef} className="min-h-0 flex-1 space-y-3 overflow-y-auto p-4">
        {!state && (
          <EmptyState
            icon={<Sparkles className="h-10 w-10" />}
            title="Describe a machine fault"
            message="The agent narrows probable causes step by step. Pick a number to drill in, or fork to explore an alternative."
          />
        )}

        {state?.messages.map((m, i) => (
          <motion.div
            key={i}
            initial={{ opacity: 0, y: 8 }}
            animate={{ opacity: 1, y: 0 }}
            className={"flex gap-2.5 " + (m.role === "user" ? "flex-row-reverse" : "")}
          >
            <div
              className={
                "grid h-7 w-7 shrink-0 place-items-center rounded-lg " +
                (m.role === "user" ? "bg-brand/20 text-brand" : "bg-accent/15 text-accent")
              }
            >
              {m.role === "user" ? <User className="h-3.5 w-3.5" /> : <Sparkles className="h-3.5 w-3.5" />}
            </div>
            <div
              className={
                "max-w-[80%] whitespace-pre-wrap rounded-2xl px-3.5 py-2.5 text-sm leading-relaxed " +
                (m.role === "user"
                  ? "bg-brand/15 text-fg"
                  : "border border-border bg-surface/70 text-fg/90")
              }
            >
              {m.content}
            </div>
          </motion.div>
        ))}

        {send.isPending && (
          <div className="flex items-center gap-2 text-sm text-muted">
            <Spinner className="h-4 w-4" /> diagnosing…
          </div>
        )}
        {err && (
          <div className="rounded-xl border border-problem/30 bg-problem/10 px-3 py-2 text-sm text-problem">
            {err}
          </div>
        )}
      </div>

      {/* interactive option cards */}
      <AnimatePresence>
        {options.length > 0 && (
          <motion.div
            initial={{ opacity: 0, height: 0 }}
            animate={{ opacity: 1, height: "auto" }}
            exit={{ opacity: 0, height: 0 }}
            className="border-t border-border px-4 py-3"
          >
            <div className="mb-2 text-xs font-semibold uppercase tracking-wider text-muted">
              Probable causes — pick one or fork
            </div>
            <div className="grid max-h-44 gap-2 overflow-y-auto sm:grid-cols-2">
              {options.map((o, i) => {
                const color = NODE_TYPE_COLOR[o.node_type] ?? "#7c5cff";
                return (
                  <div
                    key={o.node_id}
                    className="group rounded-xl border border-border bg-surface/60 p-2.5 transition-colors hover:border-brand/50"
                  >
                    <div className="flex items-center justify-between gap-2">
                      <span className="flex items-center gap-1.5 text-[11px] font-semibold" style={{ color }}>
                        <span className="h-2 w-2 rounded-full" style={{ background: color }} />
                        {o.vendor}
                      </span>
                      <span className="flex items-center gap-1.5">
                        {o.n_evidence > 0 && (
                          <button
                            onClick={() => setSourceNodeId(o.node_id)}
                            className="rounded-md p-0.5 text-muted transition-colors hover:bg-elevated hover:text-accent"
                            title={`View source evidence (${o.n_evidence})`}
                          >
                            <FileSearch className="h-3 w-3" />
                          </button>
                        )}
                        <span className="text-[11px] font-bold text-fg">{Math.round(o.probability * 100)}%</span>
                      </span>
                    </div>
                    <button
                      onClick={() => submit(String(i + 1))}
                      className="mt-1 block w-full text-left text-sm font-medium text-fg hover:text-brand"
                    >
                      {i + 1}. {o.title}
                    </button>
                    <div className="mt-1.5">
                      <ProbabilityBar value={o.probability} color={color} />
                    </div>
                    <div className="mt-1.5 flex items-center justify-between">
                      <span className="text-[10px] text-muted">
                        {o.has_children ? "has sub-causes" : "solution"}
                      </span>
                      <button
                        onClick={() => submit(`fork ${i + 1}`)}
                        className="flex items-center gap-1 rounded-md px-1.5 py-0.5 text-[10px] text-muted opacity-0 transition-opacity hover:bg-elevated hover:text-accent group-hover:opacity-100"
                      >
                        <GitBranch className="h-3 w-3" /> fork
                      </button>
                    </div>
                  </div>
                );
              })}
            </div>
          </motion.div>
        )}
      </AnimatePresence>

      {/* input */}
      <div className="border-t border-border p-3">
        {!state && (
          <div className="mb-2 flex flex-wrap gap-1.5">
            {SUGGESTIONS.map((s) => (
              <button
                key={s}
                onClick={() => submit(s)}
                className="rounded-full border border-border bg-elevated/40 px-2.5 py-1 text-xs text-muted transition-colors hover:border-brand/50 hover:text-fg"
              >
                {s}
              </button>
            ))}
          </div>
        )}
        <div className="flex items-center gap-2">
          <input
            value={input}
            onChange={(e) => setInput(e.target.value)}
            onKeyDown={(e) => e.key === "Enter" && submit(input)}
            placeholder="Describe the fault, or type a number / 'fork N'…"
            className="flex-1 rounded-xl border border-border bg-elevated/40 px-3.5 py-2.5 text-sm text-fg outline-none placeholder:text-muted focus:border-brand/60"
          />
          <button
            onClick={() => submit(input)}
            disabled={send.isPending || !input.trim()}
            className="grid h-10 w-10 place-items-center rounded-xl bg-gradient-to-br from-brand to-accent text-white shadow-glow transition-transform hover:scale-105 disabled:opacity-40"
          >
            <Send className="h-4 w-4" />
          </button>
        </div>
      </div>

      {sourceNodeId && (
        <SourceGroundingViewer nodeId={sourceNodeId} onClose={() => setSourceNodeId(null)} />
      )}
    </div>
  );
}
