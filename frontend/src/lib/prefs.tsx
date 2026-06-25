// App-wide preferences (theme, motion, retrieval defaults), persisted to
// localStorage. The Settings page writes these; Search/GraphRAG Fault Tree Analysis read the retrieval
// defaults; AppShell + App read theme/reduceMotion. Single source of truth.
import { createContext, useContext, useEffect, useMemo, useState, type ReactNode } from "react";

export type Theme = "dark" | "light";
export type VendorPref = string | null;

interface Prefs {
  theme: Theme;
  reduceMotion: boolean;
  vendor: VendorPref;
  topK: number;
  topN: number;
  hyde: boolean;
}

interface PrefsCtx extends Prefs {
  toggleTheme: () => void;
  setTheme: (t: Theme) => void;
  setReduceMotion: (v: boolean) => void;
  setVendor: (v: VendorPref) => void;
  setTopK: (v: number) => void;
  setTopN: (v: number) => void;
  setHyde: (v: boolean) => void;
  reset: () => void;
}

const DEFAULTS: Prefs = {
  theme: "dark",
  reduceMotion: false,
  vendor: null,
  topK: 40,
  topN: 5,
  hyde: false,
};

const KEY = "fta-prefs";

function load(): Prefs {
  if (typeof window === "undefined") return DEFAULTS;
  const osReduce =
    typeof matchMedia !== "undefined" && matchMedia("(prefers-reduced-motion: reduce)").matches;
  const legacyTheme = localStorage.getItem("fta-theme") as Theme | null;
  const base: Prefs = { ...DEFAULTS, reduceMotion: osReduce, theme: legacyTheme ?? DEFAULTS.theme };
  try {
    const raw = localStorage.getItem(KEY);
    if (!raw) return base;
    return { ...base, ...(JSON.parse(raw) as Partial<Prefs>) };
  } catch {
    return base;
  }
}

const Ctx = createContext<PrefsCtx | null>(null);

export function PrefsProvider({ children }: { children: ReactNode }) {
  const [prefs, setPrefs] = useState<Prefs>(load);

  useEffect(() => {
    const root = document.documentElement;
    root.classList.toggle("light", prefs.theme === "light");
    root.classList.toggle("dark", prefs.theme === "dark");
    root.classList.toggle("reduce-motion", prefs.reduceMotion);
    localStorage.setItem(KEY, JSON.stringify(prefs));
    localStorage.setItem("fta-theme", prefs.theme); // back-compat
  }, [prefs]);

  const value = useMemo<PrefsCtx>(
    () => ({
      ...prefs,
      toggleTheme: () => setPrefs((p) => ({ ...p, theme: p.theme === "dark" ? "light" : "dark" })),
      setTheme: (theme) => setPrefs((p) => ({ ...p, theme })),
      setReduceMotion: (reduceMotion) => setPrefs((p) => ({ ...p, reduceMotion })),
      setVendor: (vendor) => setPrefs((p) => ({ ...p, vendor })),
      setTopK: (topK) => setPrefs((p) => ({ ...p, topK })),
      setTopN: (topN) => setPrefs((p) => ({ ...p, topN })),
      setHyde: (hyde) => setPrefs((p) => ({ ...p, hyde })),
      reset: () => setPrefs((p) => ({ ...DEFAULTS, theme: p.theme })),
    }),
    [prefs]
  );

  return <Ctx.Provider value={value}>{children}</Ctx.Provider>;
}

export function usePrefs() {
  const ctx = useContext(Ctx);
  if (!ctx) throw new Error("usePrefs must be used within PrefsProvider");
  return ctx;
}

export function useReduceMotion() {
  return usePrefs().reduceMotion;
}
