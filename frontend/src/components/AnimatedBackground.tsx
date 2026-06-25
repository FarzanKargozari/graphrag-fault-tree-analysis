// Shared ambient backdrop: animated grid + drifting glow orbs + aurora wash.
// Mounted once in AppShell behind all content. Pure CSS animations, so the
// global .reduce-motion / prefers-reduced-motion rules freeze it for free.
export function AnimatedBackground() {
  return (
    <div aria-hidden className="pointer-events-none fixed inset-0 z-0 overflow-hidden">
      {/* base wash */}
      <div className="absolute inset-0 bg-bg" />

      {/* aurora */}
      <div
        className="absolute -inset-[25%] animate-aurora blur-3xl"
        style={{
          background:
            "conic-gradient(from 120deg at 50% 50%, rgb(var(--brand) / 0.12), rgb(var(--brand-2) / 0.12), rgb(var(--accent) / 0.08), transparent 55%)",
        }}
      />

      {/* animated grid */}
      <div className="absolute inset-0 grid-bg animate-grid-move opacity-70" />

      {/* drifting orbs */}
      <div
        className="absolute left-[12%] top-[8%] h-[380px] w-[380px] animate-floating-orb rounded-full blur-[120px]"
        style={{ background: "rgb(var(--brand-2) / 0.14)" }}
      />
      <div
        className="absolute right-[8%] top-[42%] h-[340px] w-[340px] animate-floating-orb rounded-full blur-[120px]"
        style={{ background: "rgb(var(--brand) / 0.12)", animationDuration: "16s" }}
      />
      <div
        className="absolute bottom-[6%] left-[42%] h-[300px] w-[300px] animate-floating-orb rounded-full blur-[120px]"
        style={{ background: "rgb(var(--accent) / 0.08)", animationDuration: "20s" }}
      />

      {/* edge vignette → fades to bg (theme-safe) */}
      <div
        className="absolute inset-0"
        style={{ background: "radial-gradient(120% 80% at 50% 0%, transparent 55%, rgb(var(--bg) / 0.65))" }}
      />
    </div>
  );
}
