import { AnimatePresence, motion } from "framer-motion";
import { Cpu } from "lucide-react";
import { useEffect, useState } from "react";
import { EASE_OUT_EXPO } from "../lib/motion";
import { useReduceMotion } from "../lib/prefs";

// One-shot branded intro on first load of a session. Skippable (click), and
// auto-skipped under reduced motion. Gated by sessionStorage so it plays once.
export function BootSequence() {
  const reduce = useReduceMotion();
  const [done, setDone] = useState(
    () => reduce || (typeof sessionStorage !== "undefined" && sessionStorage.getItem("fta-booted") === "1")
  );

  useEffect(() => {
    if (done) return;
    sessionStorage.setItem("fta-booted", "1");
    const t = setTimeout(() => setDone(true), 2200);
    return () => clearTimeout(t);
  }, [done]);

  return (
    <AnimatePresence>
      {!done && (
        <motion.div
          initial={{ opacity: 1 }}
          exit={{ opacity: 0, transition: { duration: 0.6, ease: EASE_OUT_EXPO } }}
          onClick={() => setDone(true)}
          className="fixed inset-0 z-[200] grid cursor-pointer place-items-center bg-bg"
        >
          <div className="absolute inset-0 grid-bg animate-grid-move opacity-40" />
          <div
            className="absolute inset-0"
            style={{ background: "radial-gradient(60% 60% at 50% 50%, transparent, rgb(var(--bg)))" }}
          />

          <div className="relative flex flex-col items-center gap-6">
            <motion.div
              initial={{ scale: 0.6, opacity: 0, rotate: -18 }}
              animate={{ scale: 1, opacity: 1, rotate: 0 }}
              transition={{ duration: 0.8, ease: EASE_OUT_EXPO }}
              className="relative grid h-20 w-20 place-items-center rounded-2xl bg-gradient-to-br from-brand via-brand-2 to-accent shadow-glow"
            >
              <Cpu className="h-9 w-9 text-white" />
              <span className="absolute inset-0 rounded-2xl animate-pulse-ring" />
            </motion.div>

            <div className="text-center">
              <motion.div
                initial={{ opacity: 0, y: 10 }}
                animate={{ opacity: 1, y: 0 }}
                transition={{ delay: 0.25 }}
                className="gradient-text text-2xl font-extrabold tracking-tight"
              >
                GraphRAG Fault Tree Analysis
              </motion.div>
              <motion.div
                initial={{ opacity: 0 }}
                animate={{ opacity: 1 }}
                transition={{ delay: 0.4 }}
                className="mt-1 text-[11px] uppercase tracking-[0.3em] text-muted"
              >
                Industrial GraphRAG
              </motion.div>
            </div>

            <div className="h-1 w-48 overflow-hidden rounded-full bg-elevated">
              <motion.div
                className="h-full rounded-full bg-gradient-to-r from-brand to-accent"
                initial={{ width: "0%" }}
                animate={{ width: "100%" }}
                transition={{ duration: 1.9, ease: "easeInOut" }}
              />
            </div>
            <div className="text-[11px] text-muted">tap to skip</div>
          </div>
        </motion.div>
      )}
    </AnimatePresence>
  );
}
