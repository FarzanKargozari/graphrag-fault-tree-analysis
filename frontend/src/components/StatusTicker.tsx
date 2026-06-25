import { useQuery } from "@tanstack/react-query";
import { api } from "../lib/api";

// Live backend health, polled from the real /api/health endpoint.
function useHealth() {
  const { isLoading, isError } = useQuery({
    queryKey: ["health"],
    queryFn: api.health,
    refetchInterval: 15_000,
    retry: false,
  });
  const state: "checking" | "online" | "offline" = isLoading
    ? "checking"
    : isError
    ? "offline"
    : "online";
  const color =
    state === "online"
      ? "rgb(var(--ok))"
      : state === "offline"
      ? "rgb(var(--danger))"
      : "rgb(var(--muted))";
  const label = state === "online" ? "Online" : state === "offline" ? "Offline" : "Checking…";
  return { state, color, label };
}

function Dot({ color, live }: { color: string; live: boolean }) {
  return (
    <span className="relative grid h-2 w-2 place-items-center">
      <span className="h-2 w-2 rounded-full" style={{ background: color }} />
      {live && (
        <span
          className="absolute h-2 w-2 animate-live-pulse rounded-full"
          style={{ background: color }}
        />
      )}
    </span>
  );
}

/** Compact pill for the topbar. */
export function StatusPill() {
  const { color, state } = useHealth();
  return (
    <span className="hidden items-center gap-2 rounded-full bg-elevated/50 px-3 py-1.5 text-xs text-muted md:flex">
      <Dot color={color} live={state === "online"} />
      Industrial GraphRAG
    </span>
  );
}

/** Full card for the sidebar footer. */
export function StatusTicker() {
  const { color, state, label } = useHealth();
  return (
    <div className="rounded-xl border border-border bg-elevated/40 px-3 py-2.5">
      <div className="flex items-center justify-between">
        <span className="text-xs font-semibold text-fg">Backend</span>
        <span className="flex items-center gap-1.5 text-[11px] font-medium" style={{ color }}>
          <Dot color={color} live={state === "online"} /> {label}
        </span>
      </div>
      <div className="mt-1.5 font-mono text-[11px] text-muted">FastAPI · Qdrant · Cohere</div>
    </div>
  );
}
