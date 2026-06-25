import { Gauge, Moon, RotateCcw, Sparkles, Sun, Wand2, Zap } from "lucide-react";
import { Pill, Slider, Toggle } from "../components/controls";
import { GlassPanel, SectionTitle } from "../components/ui";
import { usePrefs } from "../lib/prefs";
import { VENDORS } from "../lib/types";
import { cn, VENDOR_TINT } from "../lib/utils";

export default function Settings() {
  const {
    theme,
    setTheme,
    reduceMotion,
    setReduceMotion,
    vendor,
    setVendor,
    topK,
    setTopK,
    topN,
    setTopN,
    hyde,
    setHyde,
    reset,
  } = usePrefs();

  return (
    <div className="h-full overflow-y-auto p-6">
      <div className="mx-auto max-w-2xl space-y-6">
        {/* Appearance */}
        <GlassPanel className="p-5">
          <SectionTitle sub="theme & motion">Appearance</SectionTitle>

          <div className="mb-2 text-xs font-semibold uppercase tracking-wider text-muted">Theme</div>
          <div className="grid grid-cols-2 gap-3">
            <ThemeButton active={theme === "dark"} onClick={() => setTheme("dark")} icon={<Moon className="h-4 w-4" />} label="Dark" />
            <ThemeButton active={theme === "light"} onClick={() => setTheme("light")} icon={<Sun className="h-4 w-4" />} label="Light" />
          </div>

          <div className="mt-4">
            <Toggle
              checked={reduceMotion}
              onChange={setReduceMotion}
              icon={<Zap className="h-4 w-4 text-accent" />}
              label="Reduce motion"
            />
            <p className="mt-1.5 px-1 text-[11px] text-muted">
              Freezes the animated background, transitions and effects. Also respects your OS setting.
            </p>
          </div>
        </GlassPanel>

        {/* Retrieval defaults */}
        <GlassPanel className="p-5">
          <SectionTitle sub="seed Search & the GraphRAG Fault Tree Analysis agent">Pipeline defaults</SectionTitle>

          <div className="mb-2 text-xs font-semibold uppercase tracking-wider text-muted">Default vendor</div>
          <div className="flex flex-wrap gap-1.5">
            <Pill active={vendor === null} onClick={() => setVendor(null)} tint="#94a3b8">
              All
            </Pill>
            {VENDORS.map((v) => (
              <Pill key={v} active={vendor === v} onClick={() => setVendor(v)} tint={VENDOR_TINT[v]}>
                {v}
              </Pill>
            ))}
          </div>

          <div className="mt-5 space-y-5">
            <Slider label="ANN top_k" value={topK} min={5} max={100} step={5} onChange={setTopK} />
            <Slider label="Rerank top_n" value={topN} min={1} max={20} step={1} onChange={setTopN} />
            <Toggle
              checked={hyde}
              onChange={setHyde}
              icon={<Sparkles className="h-4 w-4 text-accent" />}
              label="HyDE expansion"
            />
          </div>
        </GlassPanel>

        {/* Reset */}
        <div className="flex items-center justify-between rounded-2xl border border-border bg-elevated/30 px-5 py-4">
          <div className="flex items-center gap-2 text-sm text-muted">
            <Gauge className="h-4 w-4" /> Restore pipeline defaults (keeps theme)
          </div>
          <button
            onClick={reset}
            className="flex items-center gap-2 rounded-xl border border-border bg-elevated/60 px-3 py-2 text-sm text-fg transition-colors hover:border-brand/50"
          >
            <RotateCcw className="h-3.5 w-3.5" /> Reset
          </button>
        </div>

        <div className="flex items-center justify-center gap-2 pt-2 text-xs text-muted">
          <Wand2 className="h-3.5 w-3.5 text-brand" /> Preferences are saved to this browser.
        </div>
      </div>
    </div>
  );
}

function ThemeButton({
  active,
  onClick,
  icon,
  label,
}: {
  active: boolean;
  onClick: () => void;
  icon: React.ReactNode;
  label: string;
}) {
  return (
    <button
      onClick={onClick}
      className={cn(
        "flex items-center justify-center gap-2 rounded-xl border px-4 py-3 text-sm font-semibold transition-all",
        active
          ? "border-brand/50 bg-brand/15 text-fg ring-1 ring-brand/30"
          : "border-border bg-elevated/40 text-muted hover:text-fg"
      )}
    >
      {icon}
      {label}
    </button>
  );
}
