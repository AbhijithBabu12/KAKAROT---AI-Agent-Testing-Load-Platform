import { animate, motion, useMotionValue, useTransform } from "framer-motion";
import { ArrowDown, Loader2, RefreshCw } from "lucide-react";
import { useEffect, useRef, useState, type ReactNode } from "react";
import { BlurCrossfadeIcon } from "./BlurCrossfadeIcon";

interface RubberBandRefreshProps {
  onRefresh: () => Promise<void> | void;
  isRefreshing: boolean;
  children: ReactNode;
}

const MAX_PULL = 112;
const TRIGGER_THRESHOLD = 62;

/**
 * Wraps the main workspace with an edge rubber-band overscroll gesture:
 * dragging down or wheel-scrolling past the top edge stretches the container
 * with spring resistance and triggers a refresh on release.
 */
export function RubberBandRefresh({
  onRefresh,
  isRefreshing,
  children,
}: RubberBandRefreshProps) {
  const pullY = useMotionValue(0);
  const [armed, setArmed] = useState(false);

  const dragStartY = useRef<number | null>(null);
  const wheelTimeout = useRef<number | null>(null);
  const isPulling = useRef(false);

  const indicatorOpacity = useTransform(pullY, [0, 20, TRIGGER_THRESHOLD], [0, 0.55, 1]);
  const indicatorScale = useTransform(pullY, [0, TRIGGER_THRESHOLD], [0.85, 1]);

  useEffect(() => {
    if (!isRefreshing && pullY.get() > 0 && !isPulling.current) {
      animate(pullY, 0, {
        type: "spring",
        stiffness: 340,
        damping: 26,
      });
    }
  }, [isRefreshing, pullY]);

  const applyPull = (rawDelta: number) => {
    // Logarithmic/diminishing rubber-band resistance
    const resisted = Math.min(MAX_PULL, Math.max(0, rawDelta * 0.45));
    pullY.set(resisted);
    setArmed(resisted >= TRIGGER_THRESHOLD);
  };

  const releasePull = async () => {
    isPulling.current = false;
    dragStartY.current = null;
    const current = pullY.get();

    if (current >= TRIGGER_THRESHOLD && !isRefreshing) {
      setArmed(false);
      animate(pullY, 54, { type: "spring", stiffness: 360, damping: 28 });
      await onRefresh();
      animate(pullY, 0, { type: "spring", stiffness: 320, damping: 26 });
    } else {
      setArmed(false);
      animate(pullY, 0, { type: "spring", stiffness: 380, damping: 28 });
    }
  };

  const handleTouchStart = (e: React.TouchEvent) => {
    if (window.scrollY > 2 || isRefreshing) return;
    dragStartY.current = e.touches[0].clientY;
    isPulling.current = true;
  };

  const handleTouchMove = (e: React.TouchEvent) => {
    if (dragStartY.current === null || window.scrollY > 2) return;
    const delta = e.touches[0].clientY - dragStartY.current;
    if (delta > 0) {
      applyPull(delta);
    }
  };

  const handlePointerDown = (e: React.PointerEvent) => {
    if (e.pointerType === "touch") return;
    // Allow dragging from non-interactive areas near top when scrolled to top
    const target = e.target as HTMLElement;
    if (
      window.scrollY > 2 ||
      isRefreshing ||
      target.closest("button, input, textarea, select, a, label")
    ) {
      return;
    }
    dragStartY.current = e.clientY;
    isPulling.current = true;
  };

  const handlePointerMove = (e: React.PointerEvent) => {
    if (e.pointerType === "touch" || !isPulling.current || dragStartY.current === null) {
      return;
    }
    const delta = e.clientY - dragStartY.current;
    if (delta > 6 && window.scrollY <= 2) {
      applyPull(delta);
    }
  };

  const handleWheel = (e: React.WheelEvent) => {
    // Support mouse-wheel / trackpad upward overscroll at top edge
    if (window.scrollY > 2 || isRefreshing) return;
    if (e.deltaY < 0) {
      isPulling.current = true;
      const next = Math.min(MAX_PULL, pullY.get() + Math.abs(e.deltaY) * 0.32);
      pullY.set(next);
      setArmed(next >= TRIGGER_THRESHOLD);

      if (wheelTimeout.current) {
        window.clearTimeout(wheelTimeout.current);
      }
      wheelTimeout.current = window.setTimeout(() => {
        void releasePull();
      }, 140);
    }
  };

  const iconKey = isRefreshing ? "refreshing" : armed ? "armed" : "idle";

  return (
    <div
      className="relative min-h-screen overflow-x-hidden"
      onTouchStart={handleTouchStart}
      onTouchMove={handleTouchMove}
      onTouchEnd={() => void releasePull()}
      onPointerDown={handlePointerDown}
      onPointerMove={handlePointerMove}
      onPointerUp={() => {
        if (isPulling.current) void releasePull();
      }}
      onPointerCancel={() => {
        if (isPulling.current) void releasePull();
      }}
      onWheel={handleWheel}
    >
      {/* Top rubber-band pull indicator */}
      <motion.div
        style={{
          opacity: isRefreshing ? 1 : indicatorOpacity,
          scale: isRefreshing ? 1 : indicatorScale,
        }}
        role="status"
        aria-live="polite"
        className="pointer-events-none fixed left-1/2 top-3 z-40 -translate-x-1/2"
      >
        <div className="flex items-center gap-2 rounded-full border border-[var(--color-accent)]/40 bg-[var(--color-paper-2)]/95 px-4 py-1.5 text-xs font-medium text-[var(--color-ink-2)] shadow-none backdrop-blur-md">
          <BlurCrossfadeIcon iconKey={iconKey} className="text-[var(--color-accent)]">
            {isRefreshing ? (
              <Loader2 className="h-3.5 w-3.5 animate-spin" />
            ) : armed ? (
              <RefreshCw className="h-3.5 w-3.5" />
            ) : (
              <ArrowDown className="h-3.5 w-3.5" />
            )}
          </BlurCrossfadeIcon>
          <span>
            {isRefreshing
              ? "Refreshing telemetry..."
              : armed
                ? "Release to refresh"
                : "Pull past edge to refresh"}
          </span>
        </div>
      </motion.div>

      <motion.div style={{ y: pullY }}>{children}</motion.div>
    </div>
  );
}
