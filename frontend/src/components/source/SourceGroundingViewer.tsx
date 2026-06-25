// Cinematic source-grounding viewer — the hero visual for evidence grounding.
//
// Lifted from the original graph-only PdfPreview modal into a shared component
// so QA and chat modes can reuse it (keyed by nodeId). Over the rendered PDF
// page it layers five motion stages — scan beam → border draw-on → Ken-Burns
// zoom/pan → spotlight dim → numbered citation badges — all GPU-friendly
// (opacity / transform / SVG pathLength). Under reduced motion every stage is
// skipped and the final, fully-revealed state paints instantly.
import { useQuery } from "@tanstack/react-query";
import { AnimatePresence, motion } from "framer-motion";
import { FileText, ScanLine, X } from "lucide-react";
import { useMemo, useState } from "react";
import { api } from "../../lib/api";
import type { PdfPage, Region } from "../../lib/types";
import { useReduceMotion } from "../../lib/prefs";
import {
  EASE_OUT_EXPO,
  badgePop,
  drawBorder,
  scanBeam,
  spotlightReveal,
} from "../../lib/motion";
import { Spinner } from "../ui";
import { shortDoc } from "../../lib/utils";

type DrawRegion = Region & { norm: NonNullable<Region["norm"]> };

/** Regions carrying a `norm` box are the only ones we can draw on the page. */
function drawable(page: PdfPage | undefined): DrawRegion[] {
  if (!page) return [];
  return page.regions.filter((r): r is DrawRegion => !!r.norm);
}

const ACCENT = "rgb(var(--accent))"; // cyan
const BRAND = "rgb(var(--brand))"; // violet

/**
 * Ken-Burns transform for the page container: gently scale up and slide so the
 * first region's center drifts toward the middle of the frame. Pan is computed
 * in the *scaled* coordinate space and clamped so the image never reveals an
 * edge gap.
 */
function kenBurns(region: DrawRegion | undefined, scale: number) {
  if (!region) return { x: "0%", y: "0%" };
  const cx = region.norm.x + region.norm.w / 2; // 0..1
  const cy = region.norm.y + region.norm.h / 2;
  // Offset (in % of element size) needed to move the region center to 50%.
  const max = ((scale - 1) / 2) * 100; // half the overflow on each axis
  const dx = (0.5 - cx) * scale * 100;
  const dy = (0.5 - cy) * scale * 100;
  const clamp = (v: number) => Math.max(-max, Math.min(max, v));
  return { x: `${clamp(dx)}%`, y: `${clamp(dy)}%` };
}

export function SourceGroundingViewer({
  nodeId,
  onClose,
}: {
  nodeId: string;
  onClose: () => void;
}) {
  const { data, isLoading, error } = useQuery({
    queryKey: ["nodePdf", nodeId],
    queryFn: () => api.nodePdf(nodeId),
  });
  const [pageIdx, setPageIdx] = useState(0);
  const reduce = useReduceMotion();

  const page = data?.pages[pageIdx];
  const regions = useMemo(() => drawable(page), [page]);

  // Total drawable regions across every page → drives the empty state.
  const anyEvidence = useMemo(
    () => (data?.pages ?? []).some((p) => p.regions.some((r) => r.norm)),
    [data]
  );

  const ZOOM = 1.09;
  const pan = useMemo(() => kenBurns(regions[0], ZOOM), [regions]);

  return (
    <AnimatePresence>
      <motion.div
        initial={{ opacity: 0 }}
        animate={{ opacity: 1 }}
        exit={{ opacity: 0 }}
        onClick={onClose}
        className="fixed inset-0 z-50 grid place-items-center bg-black/70 p-6 backdrop-blur-sm"
      >
        <motion.div
          initial={{ scale: 0.95, opacity: 0, y: 10 }}
          animate={{ scale: 1, opacity: 1, y: 0 }}
          exit={{ scale: 0.97, opacity: 0 }}
          transition={{ duration: 0.25, ease: EASE_OUT_EXPO }}
          onClick={(e) => e.stopPropagation()}
          className="glass-strong flex max-h-[88vh] w-full max-w-5xl flex-col overflow-hidden rounded-2xl"
        >
          <div className="flex items-center justify-between border-b border-border px-5 py-3">
            <div className="flex items-center gap-2 text-sm font-semibold text-fg">
              <FileText className="h-4 w-4 text-brand" />
              Source grounding · {data?.title ?? ""}
            </div>
            <button
              onClick={onClose}
              className="rounded-lg p-1.5 text-muted hover:bg-elevated hover:text-fg"
            >
              <X className="h-4 w-4" />
            </button>
          </div>

          {isLoading && (
            <div className="grid h-72 place-items-center text-muted">
              <Spinner className="h-6 w-6" />
            </div>
          )}
          {error && (
            <div className="p-6 text-sm text-problem">Could not load source pages.</div>
          )}

          {data && (!data.pages.length || !anyEvidence) && (
            <div className="grid h-72 place-items-center px-6 text-center">
              <div className="flex flex-col items-center gap-2 text-muted">
                <ScanLine className="h-7 w-7 opacity-50" />
                <div className="text-sm">No source evidence found for this node.</div>
              </div>
            </div>
          )}

          {data && data.pages.length > 0 && anyEvidence && page && (
            <div className="flex min-h-0 flex-1 flex-col gap-3 p-5 md:flex-row">
              {/* Page tabs */}
              {data.pages.length > 1 && (
                <div className="flex gap-2 overflow-x-auto md:w-32 md:flex-col md:overflow-y-auto">
                  {data.pages.map((p, i) => (
                    <button
                      key={i}
                      onClick={() => setPageIdx(i)}
                      className={
                        "shrink-0 rounded-lg border px-3 py-2 text-left text-xs transition-colors " +
                        (i === pageIdx
                          ? "border-brand/50 bg-brand/15 text-fg"
                          : "border-border bg-elevated/40 text-muted hover:text-fg")
                      }
                    >
                      <div className="font-semibold">Page {p.page}</div>
                      <div className="truncate opacity-70">{shortDoc(p.source_document_id)}</div>
                    </button>
                  ))}
                </div>
              )}

              {/* Page render with cinematic evidence overlay */}
              <div className="relative min-h-0 flex-1 overflow-hidden rounded-xl bg-black/40 p-2">
                {page.image_url ? (
                  <div className="grid h-full place-items-center">
                    {/* `key` restarts the whole cinematic sequence per page. */}
                    <PageStage
                      key={`${nodeId}:${pageIdx}`}
                      page={page}
                      regions={regions}
                      pan={pan}
                      zoom={ZOOM}
                      reduce={reduce}
                    />
                  </div>
                ) : (
                  <div className="grid h-48 place-items-center text-sm text-muted">
                    No page render available for this evidence.
                  </div>
                )}
              </div>

              {/* Evidence snippet */}
              <div className="md:w-72">
                <div className="mb-2 text-xs font-semibold uppercase tracking-wider text-muted">
                  Evidence snippet
                </div>
                <div className="rounded-xl border border-border bg-elevated/40 p-3 text-sm leading-relaxed text-fg/90">
                  “{page.text_snippet}”
                </div>
                <div className="mt-3 text-xs text-muted">
                  {regions.length > 0
                    ? `${regions.length} region${regions.length > 1 ? "s" : ""} highlighted on page ${page.page}.`
                    : "Snippet shown; exact bbox not matched on this page."}
                </div>
                {regions.length > 0 && (
                  <ul className="mt-3 space-y-1.5">
                    {regions.map((r, i) => (
                      <li
                        key={i}
                        className="flex items-start gap-2 text-xs text-fg/75"
                      >
                        <span className="mt-px grid h-4 w-4 shrink-0 place-items-center rounded-full bg-accent/20 text-[10px] font-bold text-accent">
                          {i + 1}
                        </span>
                        <span className="line-clamp-2">
                          {r.text || r.role || `Region ${i + 1}`}
                        </span>
                      </li>
                    ))}
                  </ul>
                )}
              </div>
            </div>
          )}
        </motion.div>
      </motion.div>
    </AnimatePresence>
  );
}

/**
 * The page image plus all five cinematic layers. Split out so a `key` change
 * (node/page switch) remounts it and replays the sequence from the top.
 */
function PageStage({
  page,
  regions,
  pan,
  zoom,
  reduce,
}: {
  page: PdfPage;
  regions: DrawRegion[];
  pan: { x: string; y: string };
  zoom: number;
  reduce: boolean;
}) {
  const hasRegions = regions.length > 0;

  return (
    <div className="relative w-fit max-w-full overflow-hidden rounded-lg">
      {/* Layer 3 — Ken-Burns zoom/pan container (transform-only). */}
      <motion.div
        className="relative"
        initial={reduce || !hasRegions ? false : { scale: 1, x: "0%", y: "0%" }}
        animate={
          reduce || !hasRegions
            ? { scale: 1, x: "0%", y: "0%" }
            : { scale: zoom, x: pan.x, y: pan.y }
        }
        transition={{ duration: 3.2, ease: EASE_OUT_EXPO, delay: 0.6 }}
        style={{ transformOrigin: "center center" }}
      >
        <img
          src={page.image_url ?? ""}
          alt={`page ${page.page}`}
          className="block max-h-[60vh] w-auto select-none rounded-lg"
          draggable={false}
        />

        {/* Layers 2 + 4 — SVG overlay covering the image exactly. Holds the
            spotlight mask, the dim overlay, and the draw-on border rects. */}
        <svg
          className="pointer-events-none absolute inset-0 h-full w-full"
          viewBox="0 0 100 100"
          preserveAspectRatio="none"
          aria-hidden
        >
          {hasRegions && (
            <defs>
              <mask id="sg-spotlight" maskUnits="objectBoundingBox">
                {/* White = visible dimmer; black holes = bright regions. */}
                <rect x="0" y="0" width="100" height="100" fill="white" />
                {regions.map((r, i) => (
                  <rect
                    key={i}
                    x={r.norm.x * 100}
                    y={r.norm.y * 100}
                    width={r.norm.w * 100}
                    height={r.norm.h * 100}
                    rx="0.8"
                    fill="black"
                  />
                ))}
              </mask>
            </defs>
          )}

          {/* Layer 4 — Spotlight: dim everything except the punched-out regions. */}
          {hasRegions && (
            <motion.rect
              x="0"
              y="0"
              width="100"
              height="100"
              fill="rgba(2,6,23,0.62)"
              mask="url(#sg-spotlight)"
              variants={reduce ? undefined : spotlightReveal}
              initial={reduce ? false : "initial"}
              animate={reduce ? { opacity: 1 } : "animate"}
            />
          )}

          {/* Layer 2 — Border draw-on: stroke animates via pathLength, subtle fill. */}
          {regions.map((r, i) => (
            <g key={i}>
              <motion.rect
                x={r.norm.x * 100}
                y={r.norm.y * 100}
                width={r.norm.w * 100}
                height={r.norm.h * 100}
                rx="0.8"
                fill={ACCENT}
                fillOpacity={0.12}
                stroke={ACCENT}
                strokeWidth={0.7}
                vectorEffect="non-scaling-stroke"
                style={{ filter: `drop-shadow(0 0 3px ${ACCENT})` }}
                custom={i}
                variants={reduce ? undefined : drawBorder}
                initial={reduce ? false : "initial"}
                animate={reduce ? { pathLength: 1, opacity: 1 } : "animate"}
              />
            </g>
          ))}
        </svg>

        {/* Layer 5 — Numbered citation badges pinned at each region's corner. */}
        {regions.map((r, i) => (
          <motion.div
            key={i}
            className="absolute z-10 flex h-5 w-5 -translate-x-1/2 -translate-y-1/2 items-center justify-center rounded-full text-[10px] font-bold text-white shadow-[0_0_10px_rgba(34,211,238,0.8)] ring-1 ring-white/40"
            style={{
              left: `${r.norm.x * 100}%`,
              top: `${r.norm.y * 100}%`,
              background: `linear-gradient(135deg, ${ACCENT}, ${BRAND})`,
            }}
            custom={i}
            variants={reduce ? undefined : badgePop}
            initial={reduce ? false : "initial"}
            animate={reduce ? { scale: 1, opacity: 1 } : "animate"}
          >
            {i + 1}
          </motion.div>
        ))}
      </motion.div>

      {/* Layer 1 — Scan beam: glowing line sweeps the page once before boxes. */}
      {!reduce && hasRegions && (
        <motion.div
          className="pointer-events-none absolute inset-x-0 z-20 h-[3px]"
          style={{
            background: `linear-gradient(90deg, transparent, ${ACCENT}, transparent)`,
            boxShadow: `0 0 14px 2px ${ACCENT}`,
          }}
          variants={scanBeam}
          initial="initial"
          animate="animate"
        />
      )}
    </div>
  );
}
