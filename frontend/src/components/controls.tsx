// Shared form controls reused by Search + Settings (lifted from the old
// Playground side panel).
import { motion } from "framer-motion";
import { type ReactNode } from "react";
import { cn } from "../lib/utils";

export function Pill({
  active,
  onClick,
  tint,
  children,
}: {
  active: boolean;
  onClick: () => void;
  tint: string;
  children: ReactNode;
}) {
  return (
    <button
      onClick={onClick}
      className="rounded-full px-3 py-1.5 text-xs font-semibold transition-all hover:-translate-y-0.5"
      style={
        active
          ? { background: `${tint}22`, color: tint, border: `1px solid ${tint}66` }
          : {
              background: "rgb(var(--elevated) / 0.4)",
              color: "rgb(var(--muted))",
              border: "1px solid rgb(var(--border))",
            }
      }
    >
      {children}
    </button>
  );
}

export function Slider({
  label,
  value,
  min,
  max,
  step,
  onChange,
}: {
  label: string;
  value: number;
  min: number;
  max: number;
  step: number;
  onChange: (v: number) => void;
}) {
  return (
    <div>
      <div className="mb-1.5 flex items-center justify-between text-sm">
        <span className="text-muted">{label}</span>
        <span className="font-mono font-bold text-fg">{value}</span>
      </div>
      <input
        type="range"
        min={min}
        max={max}
        step={step}
        value={value}
        onChange={(e) => onChange(Number(e.target.value))}
        className="h-1.5 w-full cursor-pointer appearance-none rounded-full bg-elevated accent-brand"
      />
    </div>
  );
}

export function Toggle({
  checked,
  onChange,
  label,
  icon,
}: {
  checked: boolean;
  onChange: (v: boolean) => void;
  label: ReactNode;
  icon?: ReactNode;
}) {
  return (
    <label className="flex cursor-pointer items-center justify-between rounded-xl border border-border bg-elevated/40 px-3 py-2.5">
      <span className="flex items-center gap-2 text-sm text-fg">
        {icon}
        {label}
      </span>
      <button
        type="button"
        onClick={() => onChange(!checked)}
        className={cn("relative h-6 w-11 rounded-full transition-colors", checked ? "bg-brand" : "bg-elevated")}
        aria-pressed={checked}
      >
        <motion.span
          layout
          transition={{ type: "spring", stiffness: 500, damping: 35 }}
          className="absolute top-0.5 h-5 w-5 rounded-full bg-white shadow"
          style={{ left: checked ? 22 : 2 }}
        />
      </button>
    </label>
  );
}
