import { GitBranch, ListTree, Sparkles, Workflow } from "lucide-react";
import { ChatPanel } from "../components/playground/ChatPanel";
import { Pill } from "../components/controls";
import { GlassPanel } from "../components/ui";
import { usePrefs } from "../lib/prefs";
import { VENDORS } from "../lib/types";
import { VENDOR_TINT } from "../lib/utils";

export default function Fta() {
  const { vendor, setVendor } = usePrefs();

  return (
    <div className="grid h-full grid-cols-1 gap-4 overflow-hidden p-4 lg:grid-cols-[1fr_300px]">
      <GlassPanel strong className="flex min-h-0 flex-col overflow-hidden">
        <ChatPanel key={vendor ?? "all"} vendor={vendor} />
      </GlassPanel>

      <GlassPanel className="flex min-h-0 flex-col gap-5 overflow-y-auto p-4">
        <div className="flex items-center gap-2 text-sm font-bold text-fg">
          <Workflow className="h-4 w-4 text-brand" /> Diagnosis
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

        <div className="space-y-2.5">
          <Step icon={<Sparkles className="h-3.5 w-3.5 text-accent" />} title="Describe the fault">
            Type a symptom in plain language to start a diagnostic session.
          </Step>
          <Step icon={<ListTree className="h-3.5 w-3.5 text-brand-2" />} title="Drill into a cause">
            Reply with a number to walk down the most probable branch of the fault tree.
          </Step>
          <Step icon={<GitBranch className="h-3.5 w-3.5 text-ok" />} title="Fork to compare">
            Type <span className="text-accent">fork N</span> to branch and explore an alternative cause.
          </Step>
        </div>

        <div className="mt-auto rounded-xl border border-border bg-elevated/30 p-3 text-xs leading-relaxed text-muted">
          The agent narrows probable causes step by step, grounded in the fault-graph and source manuals.
        </div>
      </GlassPanel>
    </div>
  );
}

function Step({ icon, title, children }: { icon: React.ReactNode; title: string; children: React.ReactNode }) {
  return (
    <div className="rounded-xl border border-border bg-elevated/30 p-3">
      <div className="flex items-center gap-2 text-sm font-semibold text-fg">
        {icon}
        {title}
      </div>
      <div className="mt-1 text-xs leading-relaxed text-muted">{children}</div>
    </div>
  );
}
