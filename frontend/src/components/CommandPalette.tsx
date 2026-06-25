import { useQuery } from "@tanstack/react-query";
import { AnimatePresence, motion } from "framer-motion";
import { Command, CornerDownLeft, Moon, Search, Sun, Zap } from "lucide-react";
import { useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { useNavigate } from "react-router-dom";
import { api } from "../lib/api";
import { overlayBackdrop, overlayPanel } from "../lib/motion";
import { NAV_ITEMS } from "../lib/nav";
import { usePrefs } from "../lib/prefs";
import { NODE_TYPE_COLOR } from "../lib/utils";

/** Open the palette from anywhere (e.g. the topbar ⌘K button). */
export function openCommandPalette() {
  window.dispatchEvent(new Event("fta-cmdk"));
}

/** Subsequence fuzzy score; -1 if not all query chars are present. Empty → 0. */
function fuzzy(query: string, text: string): number {
  const q = query.trim().toLowerCase();
  if (!q) return 0;
  const t = text.toLowerCase();
  let qi = 0;
  let score = 0;
  let streak = 0;
  for (let ti = 0; ti < t.length && qi < q.length; ti++) {
    if (t[ti] === q[qi]) {
      qi++;
      streak++;
      score += streak;
    } else {
      streak = 0;
    }
  }
  return qi === q.length ? score : -1;
}

interface Cmd {
  id: string;
  label: string;
  sub?: string;
  icon: ReactNode;
  group: string;
  run: () => void;
}

export function CommandPalette() {
  const [open, setOpen] = useState(false);
  const [q, setQ] = useState("");
  const [active, setActive] = useState(0);
  const navigate = useNavigate();
  const { theme, toggleTheme, reduceMotion, setReduceMotion } = usePrefs();
  const inputRef = useRef<HTMLInputElement>(null);
  const listRef = useRef<HTMLDivElement>(null);

  // Hotkeys: ⌘K / Ctrl+K toggle, Esc close, plus external open event.
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        setOpen((o) => !o);
      } else if (e.key === "Escape") {
        setOpen(false);
      }
    };
    const onOpen = () => setOpen(true);
    window.addEventListener("keydown", onKey);
    window.addEventListener("fta-cmdk", onOpen);
    return () => {
      window.removeEventListener("keydown", onKey);
      window.removeEventListener("fta-cmdk", onOpen);
    };
  }, []);

  useEffect(() => {
    if (open) {
      setQ("");
      setActive(0);
      const t = setTimeout(() => inputRef.current?.focus(), 30);
      return () => clearTimeout(t);
    }
  }, [open]);

  // Node search hits the real graph search (unified graph if present).
  const { data: graphs } = useQuery({ queryKey: ["graphs"], queryFn: api.graphs, enabled: open });
  const searchGraphId = useMemo(() => {
    if (!graphs?.length) return null;
    return (graphs.find((g) => g.id === "unified") ?? graphs[0]).id;
  }, [graphs]);

  const { data: nodeResults } = useQuery({
    queryKey: ["cmdk-search", searchGraphId, q],
    queryFn: () => api.searchGraph(searchGraphId!, q),
    enabled: open && !!searchGraphId && q.trim().length >= 2,
  });

  const commands = useMemo<Cmd[]>(() => {
    const pages: Cmd[] = NAV_ITEMS.map((n) => ({
      id: "nav:" + n.to,
      label: n.label,
      sub: n.description,
      icon: <n.icon className="h-4 w-4" />,
      group: "Pages",
      run: () => {
        navigate(n.to);
        setOpen(false);
      },
    }));

    const actions: Cmd[] = [
      {
        id: "act:theme",
        label: theme === "dark" ? "Switch to light theme" : "Switch to dark theme",
        icon: theme === "dark" ? <Sun className="h-4 w-4" /> : <Moon className="h-4 w-4" />,
        group: "Actions",
        run: () => toggleTheme(),
      },
      {
        id: "act:motion",
        label: reduceMotion ? "Enable animations" : "Reduce motion",
        icon: <Zap className="h-4 w-4" />,
        group: "Actions",
        run: () => setReduceMotion(!reduceMotion),
      },
    ];

    const scored = [...pages, ...actions]
      .map((c) => ({ c, s: Math.max(fuzzy(q, c.label), c.sub ? fuzzy(q, c.sub) : -1) }))
      .filter((x) => x.s >= 0)
      .sort((a, b) => b.s - a.s)
      .map((x) => x.c);

    const nodes: Cmd[] = (nodeResults ?? []).slice(0, 6).map((r: any) => ({
      id: "node:" + r.node_id,
      label: r.title,
      sub: "Open in graph",
      icon: (
        <span
          className="h-2.5 w-2.5 rounded-full"
          style={{ background: NODE_TYPE_COLOR[r.node_type] ?? "#6c757d" }}
        />
      ),
      group: "Fault nodes",
      run: () => {
        navigate(`/graph?g=${encodeURIComponent(searchGraphId!)}&n=${encodeURIComponent(r.node_id)}`);
        setOpen(false);
      },
    }));

    return [...scored, ...nodes];
  }, [q, nodeResults, theme, reduceMotion, navigate, searchGraphId, toggleTheme, setReduceMotion]);

  // keep active index in range and scrolled into view
  useEffect(() => {
    setActive((a) => Math.min(a, Math.max(0, commands.length - 1)));
  }, [commands.length]);
  useEffect(() => {
    listRef.current?.querySelector(`[data-idx="${active}"]`)?.scrollIntoView({ block: "nearest" });
  }, [active]);

  const onInputKey = (e: React.KeyboardEvent) => {
    if (e.key === "ArrowDown") {
      e.preventDefault();
      setActive((a) => Math.min(a + 1, commands.length - 1));
    } else if (e.key === "ArrowUp") {
      e.preventDefault();
      setActive((a) => Math.max(a - 1, 0));
    } else if (e.key === "Enter") {
      e.preventDefault();
      commands[active]?.run();
    }
  };

  let prevGroup = "";

  return (
    <AnimatePresence>
      {open && (
        <motion.div
          variants={overlayBackdrop}
          initial="initial"
          animate="animate"
          exit="exit"
          onClick={() => setOpen(false)}
          className="fixed inset-0 z-[100] flex items-start justify-center bg-black/60 p-4 pt-[14vh] backdrop-blur-sm"
        >
          <motion.div
            variants={overlayPanel}
            initial="initial"
            animate="animate"
            exit="exit"
            onClick={(e) => e.stopPropagation()}
            className="glass-strong w-full max-w-xl overflow-hidden rounded-2xl border border-border shadow-card"
          >
            <div className="flex items-center gap-3 border-b border-border px-4 py-3">
              <Search className="h-4 w-4 text-muted" />
              <input
                ref={inputRef}
                value={q}
                onChange={(e) => {
                  setQ(e.target.value);
                  setActive(0);
                }}
                onKeyDown={onInputKey}
                placeholder="Search pages, actions, fault nodes…"
                className="flex-1 bg-transparent text-sm text-fg outline-none placeholder:text-muted"
              />
              <kbd className="rounded-md border border-border bg-elevated/60 px-1.5 py-0.5 text-[10px] text-muted">
                ESC
              </kbd>
            </div>

            <div ref={listRef} className="max-h-[50vh] overflow-y-auto p-2">
              {commands.length === 0 && (
                <div className="px-3 py-10 text-center text-sm text-muted">No results</div>
              )}
              {commands.map((c, i) => {
                const header = c.group !== prevGroup ? c.group : null;
                prevGroup = c.group;
                return (
                  <div key={c.id}>
                    {header && (
                      <div className="px-3 pb-1 pt-3 text-[10px] font-semibold uppercase tracking-wider text-muted">
                        {header}
                      </div>
                    )}
                    <button
                      data-idx={i}
                      onMouseMove={() => setActive(i)}
                      onClick={() => c.run()}
                      className={
                        "flex w-full items-center gap-3 rounded-xl px-3 py-2.5 text-left transition-colors " +
                        (i === active ? "bg-brand/15 text-fg ring-1 ring-brand/30" : "text-fg/80 hover:bg-elevated/60")
                      }
                    >
                      <span className="grid h-7 w-7 shrink-0 place-items-center rounded-lg bg-elevated/70 text-brand-2">
                        {c.icon}
                      </span>
                      <span className="min-w-0 flex-1">
                        <span className="block truncate text-sm font-medium">{c.label}</span>
                        {c.sub && <span className="block truncate text-xs text-muted">{c.sub}</span>}
                      </span>
                      {i === active && <CornerDownLeft className="h-3.5 w-3.5 shrink-0 text-muted" />}
                    </button>
                  </div>
                );
              })}
            </div>

            <div className="flex items-center gap-3 border-t border-border px-4 py-2 text-[11px] text-muted">
              <span className="flex items-center gap-1">
                <CornerDownLeft className="h-3 w-3" /> select
              </span>
              <span>↑↓ navigate</span>
              <span className="ml-auto flex items-center gap-1">
                <Command className="h-3 w-3" />K
              </span>
            </div>
          </motion.div>
        </motion.div>
      )}
    </AnimatePresence>
  );
}
