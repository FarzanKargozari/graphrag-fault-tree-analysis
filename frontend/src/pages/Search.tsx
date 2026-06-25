import { Settings2, Sparkles } from "lucide-react";
import { RetrievalInspector } from "../components/playground/RetrievalInspector";
import { Pill, Slider, Toggle } from "../components/controls";
import { GlassPanel } from "../components/ui";
import { usePrefs } from "../lib/prefs";
import { VENDORS } from "../lib/types";
import { VENDOR_TINT } from "../lib/utils";

export default function Search() {
  const { vendor, setVendor, topK, setTopK, topN, setTopN, hyde, setHyde } = usePrefs();

  return (
    <div className="grid h-full grid-cols-1 gap-4 overflow-hidden p-4 lg:grid-cols-[1fr_320px]">
      <GlassPanel strong className="flex min-h-0 flex-col overflow-hidden">
        <RetrievalInspector vendor={vendor} topK={topK} topN={topN} hyde={hyde} />
      </GlassPanel>

      <GlassPanel className="flex min-h-0 flex-col gap-5 overflow-y-auto p-4">
        <div className="flex items-center gap-2 text-sm font-bold text-fg">
          <Settings2 className="h-4 w-4 text-brand" /> Pipeline controls
        </div>

        <div>
          <div className="mb-2 text-xs font-semibold uppercase tracking-wider text-muted">Vendor filter</div>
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
        </div>

        <div className="space-y-5">
          <div className="text-[11px] text-muted">Parameters for embed → ANN → rerank → expand</div>
          <Slider label="ANN top_k" value={topK} min={5} max={100} step={5} onChange={setTopK} />
          <Slider label="Rerank top_n" value={topN} min={1} max={20} step={1} onChange={setTopN} />
          <Toggle
            checked={hyde}
            onChange={setHyde}
            icon={<Sparkles className="h-4 w-4 text-accent" />}
            label="HyDE expansion"
          />
        </div>

        <div className="mt-auto rounded-xl border border-border bg-elevated/30 p-3 text-xs leading-relaxed text-muted">
          <b className="text-fg/80">Tip:</b> These settings persist and also seed the GraphRAG Fault Tree Analysis agent. Lower{" "}
          <span className="text-accent">top_n</span> for precision, raise <span className="text-accent">top_k</span> for recall.
        </div>
      </GlassPanel>
    </div>
  );
}
