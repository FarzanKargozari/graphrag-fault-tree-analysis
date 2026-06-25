// Single source of truth for the sidebar + command palette + topbar titles.
import {
  GitFork,
  Library,
  Radar,
  ScanSearch,
  SlidersHorizontal,
  Workflow,
  type LucideIcon,
} from "lucide-react";

export interface NavItem {
  to: string;
  label: string;
  icon: LucideIcon;
  description: string;
  /** Small uppercase eyebrow shown above the page title in the topbar. */
  eyebrow: string;
  /** Page title shown in the topbar. */
  title: string;
  /** Match nested routes too (react-router `end`). */
  end?: boolean;
}

export const NAV_ITEMS: NavItem[] = [
  {
    to: "/",
    label: "Manuals",
    icon: Library,
    description: "Corpus overview & OCR'd manuals",
    eyebrow: "Phase 7 · Dashboard",
    title: "Manuals & Corpus",
    end: true,
  },
  {
    to: "/search",
    label: "Search",
    icon: ScanSearch,
    description: "Hybrid semantic + rerank retrieval",
    eyebrow: "Retrieval pipeline",
    title: "Semantic Search",
  },
  {
    to: "/graph",
    label: "Graph",
    icon: Workflow,
    description: "Explore the fault-graph",
    eyebrow: "Knowledge graph",
    title: "Graph Studio",
  },
  {
    to: "/fta",
    label: "GraphRAG Fault Tree Analysis",
    icon: GitFork,
    description: "Guided failure-tree diagnosis",
    eyebrow: "Diagnostic agent",
    title: "Fault-Tree Analysis",
  },
  {
    to: "/live",
    label: "Live Run",
    icon: Radar,
    description: "Pipeline status & evaluation",
    eyebrow: "Operations",
    title: "Live Run · Pipeline",
  },
  {
    to: "/settings",
    label: "Settings",
    icon: SlidersHorizontal,
    description: "Theme & pipeline preferences",
    eyebrow: "Preferences",
    title: "Settings",
  },
];

export function navByPath(pathname: string): NavItem | undefined {
  if (pathname === "/") return NAV_ITEMS[0];
  return NAV_ITEMS.find((n) => n.to !== "/" && pathname.startsWith(n.to));
}
