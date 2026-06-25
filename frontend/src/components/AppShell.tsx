import { NavLink, useLocation } from "react-router-dom";
import { AnimatePresence, motion } from "framer-motion";
import { Activity, Command, Cpu, Moon, Sun } from "lucide-react";
import { type ReactNode } from "react";
import { AnimatedBackground } from "./AnimatedBackground";
import { openCommandPalette } from "./CommandPalette";
import { StatusPill, StatusTicker } from "./StatusTicker";
import { NAV_ITEMS, navByPath } from "../lib/nav";
import { usePrefs } from "../lib/prefs";
import { cn } from "../lib/utils";

function Sidebar() {
  return (
    <aside className="z-10 flex w-72 flex-col gap-2 border-r border-border/60 bg-surface/40 p-4 backdrop-blur-xl">
      <div className="mb-6 flex items-center gap-3 px-2 pt-2">
        <div className="relative grid h-11 w-11 place-items-center rounded-xl bg-gradient-to-br from-brand via-brand-2 to-accent shadow-glow">
          <Cpu className="h-5 w-5 text-white" />
          <span className="absolute inset-0 animate-pulse-ring rounded-xl" />
        </div>
        <div>
          <div className="gradient-text text-sm font-extrabold tracking-tight">GraphRAG Fault Tree Analysis</div>
          <div className="text-[10px] uppercase tracking-widest text-muted">Industrial GraphRAG</div>
        </div>
      </div>

      <nav className="flex flex-col gap-1">
        {NAV_ITEMS.map((item) => (
          <NavLink
            key={item.to}
            to={item.to}
            end={item.end}
            className={({ isActive }) =>
              cn(
                "group relative flex items-center gap-3 rounded-xl px-2.5 py-2 transition-transform duration-300 hover:translate-x-0.5",
                isActive ? "text-fg" : "text-muted hover:text-fg"
              )
            }
          >
            {({ isActive }) => (
              <>
                {isActive && (
                  <motion.span
                    layoutId="nav-active"
                    className="absolute inset-0 rounded-xl bg-brand/15 ring-1 ring-brand/40"
                    transition={{ type: "spring", stiffness: 400, damping: 32 }}
                  />
                )}
                <span
                  className={cn(
                    "relative grid h-9 w-9 shrink-0 place-items-center rounded-lg bg-elevated/60 transition-all duration-300 group-hover:scale-110 group-hover:text-brand-2",
                    isActive && "text-brand-2 ring-1 ring-brand/40"
                  )}
                >
                  <item.icon className="h-[18px] w-[18px]" />
                </span>
                <span className="relative min-w-0">
                  <span className="block text-sm font-medium">{item.label}</span>
                  <span className="block truncate text-[11px] text-muted">{item.description}</span>
                </span>
              </>
            )}
          </NavLink>
        ))}
      </nav>

      <div className="mt-auto space-y-3">
        <div className="hairline h-px" />
        <StatusTicker />
        <div className="flex items-center gap-2 rounded-xl bg-elevated/40 px-3 py-2 text-xs text-muted">
          <Activity className="h-3.5 w-3.5 text-ok" />
          <span>Phase 7 · Dashboard</span>
        </div>
      </div>
    </aside>
  );
}

function Topbar() {
  const { theme, toggleTheme } = usePrefs();
  const loc = useLocation();
  const item = navByPath(loc.pathname);
  const eyebrow = item?.eyebrow ?? "GraphRAG Fault Tree Analysis";
  const title = item?.title ?? "GraphRAG Fault Tree Analysis";

  return (
    <header className="z-10 flex h-16 items-center justify-between border-b border-border/60 px-6">
      <AnimatePresence mode="wait">
        <motion.div
          key={title}
          initial={{ opacity: 0, y: 8 }}
          animate={{ opacity: 1, y: 0 }}
          exit={{ opacity: 0, y: -8 }}
          transition={{ duration: 0.25 }}
        >
          <div className="text-[11px] uppercase tracking-[0.2em] text-muted">{eyebrow}</div>
          <h1 className="text-xl font-bold text-fg">{title}</h1>
        </motion.div>
      </AnimatePresence>

      <div className="flex items-center gap-3">
        <StatusPill />
        <button
          onClick={openCommandPalette}
          className="hidden items-center gap-2 rounded-xl border border-border bg-elevated/50 px-3 py-1.5 text-xs text-muted transition-colors hover:text-fg sm:flex"
        >
          <Command className="h-3.5 w-3.5" />
          <span>Search</span>
          <kbd className="rounded border border-border bg-surface/60 px-1 text-[10px]">⌘K</kbd>
        </button>
        <button
          onClick={toggleTheme}
          className="grid h-9 w-9 place-items-center rounded-xl border border-border bg-elevated/50 text-muted transition-colors hover:text-fg"
          aria-label="Toggle theme"
        >
          {theme === "dark" ? <Sun className="h-4 w-4" /> : <Moon className="h-4 w-4" />}
        </button>
      </div>
    </header>
  );
}

export function AppShell({ children }: { children: ReactNode }) {
  return (
    <div className="relative flex h-screen w-screen overflow-hidden">
      <AnimatedBackground />
      <Sidebar />
      <div className="relative z-10 flex min-w-0 flex-1 flex-col">
        <Topbar />
        <main className="relative min-h-0 flex-1 overflow-hidden">{children}</main>
      </div>
    </div>
  );
}
