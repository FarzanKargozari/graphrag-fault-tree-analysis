import { motion, useMotionValue, useTransform, animate } from "framer-motion";
import { AlertTriangle, Loader2 } from "lucide-react";
import { useEffect, type ReactNode } from "react";
import { cn, NODE_TYPE_COLOR, NODE_TYPE_LABEL } from "../lib/utils";

export function GlassPanel({
  children,
  className,
  strong,
  interactive,
}: {
  children: ReactNode;
  className?: string;
  strong?: boolean;
  interactive?: boolean;
}) {
  return (
    <div
      className={cn(
        strong ? "glass-strong" : "glass",
        "rounded-2xl",
        interactive && "glow-sweep transition-all duration-500 hover:-translate-y-1 hover:shadow-card-hover",
        className
      )}
    >
      {children}
    </div>
  );
}

export function AnimatedNumber({
  value,
  decimals = 0,
  suffix = "",
}: {
  value: number;
  decimals?: number;
  suffix?: string;
}) {
  const mv = useMotionValue(0);
  const rounded = useTransform(mv, (v) =>
    decimals ? v.toFixed(decimals) : Math.round(v).toLocaleString()
  );
  useEffect(() => {
    const controls = animate(mv, value, { duration: 1.1, ease: [0.16, 1, 0.3, 1] });
    return controls.stop;
  }, [value, mv]);
  return (
    <span className="tabular-nums">
      <motion.span>{rounded}</motion.span>
      {suffix}
    </span>
  );
}

export function MetricCard({
  label,
  value,
  decimals,
  suffix,
  icon,
  accent = "var(--brand)",
  delay = 0,
  hint,
}: {
  label: string;
  value: number;
  decimals?: number;
  suffix?: string;
  icon?: ReactNode;
  accent?: string;
  delay?: number;
  hint?: string;
}) {
  return (
    <motion.div
      initial={{ opacity: 0, y: 16, scale: 0.98 }}
      animate={{ opacity: 1, y: 0, scale: 1 }}
      transition={{ delay, duration: 0.5, ease: [0.16, 1, 0.3, 1] }}
      whileHover={{ y: -4 }}
      className="glass glow-sweep relative overflow-hidden rounded-2xl p-5 transition-shadow duration-500 hover:shadow-card-hover"
    >
      {/* corner accent bloom */}
      <div
        className="pointer-events-none absolute -right-8 -top-8 h-28 w-28 rounded-full opacity-30 blur-2xl"
        style={{ background: `rgb(${accent})` }}
      />
      {/* top accent hairline */}
      <div
        className="pointer-events-none absolute inset-x-0 top-0 h-px opacity-60"
        style={{ background: `linear-gradient(90deg, transparent, rgb(${accent}), transparent)` }}
      />
      <div className="relative flex items-center justify-between">
        <span className="text-xs font-medium uppercase tracking-wider text-muted">{label}</span>
        <span style={{ color: `rgb(${accent})` }}>{icon}</span>
      </div>
      <div className="relative mt-3 text-3xl font-bold text-fg">
        <AnimatedNumber value={value} decimals={decimals} suffix={suffix} />
      </div>
      {hint && <div className="relative mt-1 text-xs text-muted">{hint}</div>}
    </motion.div>
  );
}

export function Skeleton({ className }: { className?: string }) {
  return (
    <div className={cn("relative overflow-hidden rounded-xl bg-elevated/60", className)}>
      <div className="absolute inset-0 -translate-x-full animate-shimmer bg-gradient-to-r from-transparent via-white/10 to-transparent" />
    </div>
  );
}

export function Spinner({ className }: { className?: string }) {
  return <Loader2 className={cn("animate-spin", className)} />;
}

export function Badge({
  children,
  color,
  className,
}: {
  children: ReactNode;
  color?: string;
  className?: string;
}) {
  return (
    <span
      className={cn(
        "inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-[11px] font-semibold",
        className
      )}
      style={color ? { background: `${color}22`, color, border: `1px solid ${color}55` } : undefined}
    >
      {children}
    </span>
  );
}

export function NodeTypeBadge({ type }: { type: string }) {
  const color = NODE_TYPE_COLOR[type] ?? "#6c757d";
  return <Badge color={color}>{NODE_TYPE_LABEL[type] ?? type}</Badge>;
}

export function ProbabilityBar({
  value,
  color = "var(--brand)",
  delay = 0,
}: {
  value: number;
  color?: string;
  delay?: number;
}) {
  return (
    <div className="h-1.5 w-full overflow-hidden rounded-full bg-elevated">
      <motion.div
        className="h-full rounded-full"
        style={{ background: color.startsWith("var") ? `rgb(${color})` : color }}
        initial={{ width: 0 }}
        animate={{ width: `${Math.max(2, Math.min(100, value * 100))}%` }}
        transition={{ delay, duration: 0.8, ease: [0.16, 1, 0.3, 1] }}
      />
    </div>
  );
}

export function ErrorState({
  title = "Something went wrong",
  message,
}: {
  title?: string;
  message?: string;
}) {
  return (
    <div className="flex flex-col items-center justify-center gap-3 rounded-2xl border border-problem/30 bg-problem/5 p-8 text-center">
      <AlertTriangle className="h-8 w-8 text-problem" />
      <div className="font-semibold text-fg">{title}</div>
      {message && <div className="max-w-md text-sm text-muted">{message}</div>}
    </div>
  );
}

export function EmptyState({
  icon,
  title,
  message,
}: {
  icon?: ReactNode;
  title: string;
  message?: string;
}) {
  return (
    <div className="flex flex-col items-center justify-center gap-3 p-10 text-center text-muted">
      {icon && <div className="opacity-40">{icon}</div>}
      <div className="font-medium text-fg/80">{title}</div>
      {message && <div className="max-w-sm text-sm">{message}</div>}
    </div>
  );
}

export function SectionTitle({ children, sub }: { children: ReactNode; sub?: string }) {
  return (
    <div className="mb-4 flex items-start gap-2.5">
      <span className="mt-1 h-4 w-1 shrink-0 rounded-full bg-gradient-to-b from-brand to-accent" />
      <div>
        <h2 className="text-lg font-bold tracking-tight text-fg">{children}</h2>
        {sub && <p className="text-sm text-muted">{sub}</p>}
      </div>
    </div>
  );
}
