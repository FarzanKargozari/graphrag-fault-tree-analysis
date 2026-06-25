import { motion } from "framer-motion";
import { forwardRef, type ReactNode } from "react";
import { EASE_OUT_EXPO } from "../lib/motion";
import { cn } from "../lib/utils";

interface CardProps {
  children: ReactNode;
  className?: string;
  /** Hover lift + glow-sweep sheen. Default on. */
  interactive?: boolean;
  /** Full CSS color for the corner bloom, e.g. "rgb(var(--brand))" or "#60a5fa". */
  accent?: string;
  /** Mount-in delay (seconds) for staggered grids. */
  delay?: number;
  onClick?: () => void;
}

/**
 * The standard rich surface: glass panel with a hover lift and a diagonal
 * light sweep (ported from the draft). Animates in on mount.
 */
export const Card = forwardRef<HTMLDivElement, CardProps>(function Card(
  { children, className, interactive = true, accent, delay = 0, onClick },
  ref
) {
  return (
    <motion.div
      ref={ref}
      onClick={onClick}
      initial={{ opacity: 0, y: 16, scale: 0.98 }}
      animate={{ opacity: 1, y: 0, scale: 1 }}
      transition={{ delay, duration: 0.5, ease: EASE_OUT_EXPO }}
      whileHover={interactive ? { y: -4 } : undefined}
      className={cn(
        "glass relative overflow-hidden rounded-2xl",
        interactive && "glow-sweep transition-shadow duration-500 hover:shadow-card-hover",
        onClick && "cursor-pointer",
        className
      )}
    >
      {accent && (
        <div
          className="pointer-events-none absolute -right-10 -top-10 h-28 w-28 rounded-full opacity-25 blur-2xl"
          style={{ background: accent }}
        />
      )}
      <div className="relative z-[2]">{children}</div>
    </motion.div>
  );
});
