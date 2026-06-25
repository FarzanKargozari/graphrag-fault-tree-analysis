// Shared framer-motion vocabulary so every page/panel animates consistently.
// Page-level transforms (blur/scale) are cinematic but GPU-friendly; under
// reduced motion, <MotionConfig reducedMotion> (set in App) snaps them out.
import type { Transition, Variants } from "framer-motion";

export const EASE_OUT_EXPO = [0.16, 1, 0.3, 1] as const;
export const EASE_IN_OUT = [0.65, 0, 0.35, 1] as const;

export const springSoft: Transition = { type: "spring", stiffness: 260, damping: 30 };
export const springSnappy: Transition = { type: "spring", stiffness: 420, damping: 34 };

/** Route transition used by AppShell's <AnimatePresence>. */
export const pageVariants: Variants = {
  initial: { opacity: 0, y: 14, filter: "blur(6px)" },
  animate: { opacity: 1, y: 0, filter: "blur(0px)", transition: { duration: 0.45, ease: EASE_OUT_EXPO } },
  exit: { opacity: 0, y: -10, filter: "blur(6px)", transition: { duration: 0.28, ease: EASE_OUT_EXPO } },
};

/** Wrap a group; children with `staggerItem` cascade in. */
export const staggerContainer: Variants = {
  initial: {},
  animate: { transition: { staggerChildren: 0.06, delayChildren: 0.04 } },
};

export const staggerItem: Variants = {
  initial: { opacity: 0, y: 16, scale: 0.98 },
  animate: { opacity: 1, y: 0, scale: 1, transition: { duration: 0.5, ease: EASE_OUT_EXPO } },
};

export const fadeUp: Variants = {
  initial: { opacity: 0, y: 18 },
  animate: { opacity: 1, y: 0, transition: { duration: 0.5, ease: EASE_OUT_EXPO } },
};

export const scaleIn: Variants = {
  initial: { opacity: 0, scale: 0.96 },
  animate: { opacity: 1, scale: 1, transition: { duration: 0.4, ease: EASE_OUT_EXPO } },
};

/** Overlay (command palette / modal) backdrop + panel. */
export const overlayBackdrop: Variants = {
  initial: { opacity: 0 },
  animate: { opacity: 1, transition: { duration: 0.2 } },
  exit: { opacity: 0, transition: { duration: 0.15 } },
};

export const overlayPanel: Variants = {
  initial: { opacity: 0, y: -12, scale: 0.97 },
  animate: { opacity: 1, y: 0, scale: 1, transition: { duration: 0.32, ease: EASE_OUT_EXPO } },
  exit: { opacity: 0, y: -8, scale: 0.98, transition: { duration: 0.18 } },
};

// ── Source-grounding viewer (cinematic evidence highlighting) ────────────────
// These drive the SourceGroundingViewer's scan → draw → reveal sequence. They
// are GPU-friendly (opacity / transform / SVG pathLength). Under reduced motion
// the viewer skips these entirely and paints the final state.

/** Thin glowing line that sweeps the page top→bottom once, then fades. */
export const scanBeam: Variants = {
  initial: { top: "-6%", opacity: 0 },
  animate: {
    top: ["-6%", "104%"],
    opacity: [0, 1, 1, 0],
    transition: { duration: 0.8, ease: EASE_IN_OUT, times: [0, 0.12, 0.88, 1] },
  },
};

/** SVG rect stroke that draws itself on (pathLength) then settles its fill. */
export const drawBorder: Variants = {
  initial: { pathLength: 0, opacity: 0 },
  animate: (i: number = 0) => ({
    pathLength: 1,
    opacity: 1,
    transition: {
      pathLength: { duration: 0.55, ease: EASE_OUT_EXPO, delay: 0.8 + i * 0.12 },
      opacity: { duration: 0.2, delay: 0.8 + i * 0.12 },
    },
  }),
};

/** Spotlight overlay (dims the page) eases in after the beam passes. */
export const spotlightReveal: Variants = {
  initial: { opacity: 0 },
  animate: { opacity: 1, transition: { duration: 0.6, ease: EASE_OUT_EXPO, delay: 0.7 } },
};

/** Numbered citation badge pops in as its region finishes drawing. */
export const badgePop: Variants = {
  initial: { scale: 0, opacity: 0 },
  animate: (i: number = 0) => ({
    scale: 1,
    opacity: 1,
    transition: { ...springSnappy, delay: 1.0 + i * 0.12 },
  }),
};
