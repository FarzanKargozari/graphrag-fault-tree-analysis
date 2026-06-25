import { AnimatePresence, MotionConfig, motion } from "framer-motion";
import { Suspense, lazy } from "react";
import { Route, Routes, useLocation } from "react-router-dom";
import { AppShell } from "./components/AppShell";
import { BootSequence } from "./components/BootSequence";
import { CommandPalette } from "./components/CommandPalette";
import { Spinner } from "./components/ui";
import { pageVariants } from "./lib/motion";
import { usePrefs } from "./lib/prefs";

// Code-split pages so heavy deps (reactflow, recharts) load on demand.
const Manuals = lazy(() => import("./pages/Manuals"));
const Search = lazy(() => import("./pages/Search"));
const Graph = lazy(() => import("./pages/Graph"));
const Fta = lazy(() => import("./pages/Fta"));
const LiveRun = lazy(() => import("./pages/LiveRun"));
const Settings = lazy(() => import("./pages/Settings"));

function PageLoader() {
  return (
    <div className="grid h-full place-items-center text-muted">
      <Spinner className="h-7 w-7" />
    </div>
  );
}

function AnimatedRoutes() {
  const location = useLocation();
  return (
    <AnimatePresence mode="wait">
      <motion.div
        key={location.pathname}
        variants={pageVariants}
        initial="initial"
        animate="animate"
        exit="exit"
        className="h-full"
      >
        <Suspense fallback={<PageLoader />}>
          <Routes location={location}>
            <Route path="/" element={<Manuals />} />
            <Route path="/search" element={<Search />} />
            <Route path="/graph" element={<Graph />} />
            <Route path="/fta" element={<Fta />} />
            <Route path="/live" element={<LiveRun />} />
            <Route path="/settings" element={<Settings />} />
          </Routes>
        </Suspense>
      </motion.div>
    </AnimatePresence>
  );
}

export default function App() {
  const { reduceMotion } = usePrefs();
  return (
    <MotionConfig reducedMotion={reduceMotion ? "always" : "user"}>
      <AppShell>
        <AnimatedRoutes />
      </AppShell>
      <CommandPalette />
      <BootSequence />
    </MotionConfig>
  );
}
