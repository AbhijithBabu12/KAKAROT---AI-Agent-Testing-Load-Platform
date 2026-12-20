import { animate, motion, useMotionValue, useTransform } from "framer-motion";
import { ArrowDown, Loader2, RefreshCw } from "lucide-react";
import { useEffect, useRef, useState, type ReactNode } from "react";
import { BlurCrossfadeIcon } from "./BlurCrossfadeIcon";

interface RubberBandRefreshProps {
  onRefresh: () => Promise<void> | void;
  isRefreshing: boolean;
  children: ReactNode;
}

const MAX_PULL = 96;
const TRIGGER_THRESHOLD = 58;

/**
 * Wraps the main workspace with touch pull-to-refresh at the top edge
 * without interfering with desktop mouse drags or normal wheel scrolling.
 */
export function RubberBandRefresh({
  onRefresh,
  isRefreshing,
  children,
}: RubberBandRefreshProps) {
  const pullY = useMotionValue(0);
  const [armed, setArmed] = useState(false);

  const dragStartY = useRef<number | null>(null);
  const isPulling = useRef(false);

  const indicatorOpacity = useTransform(pullY, [0, 18, TRIGGER_THRESHOLD], [0, 0.6, 1]);
  const indicatorScale = useTransform(pullY, [0, TRIGGER_THRESHOLD], [0.88, 1]);

  useEffect(() => {
    if (!isRefreshing && pullY.get() > 0 && !isPulling.current) {
      animate(pullY, 0, {
        type: "spring",
        stiffness: 340,
        damping: 28,
      });
    }
  }, [isRefreshing, pullY]);

  const applyPull = (rawDelta: number) => {
    const resisted = Math.min(MAX_PULL, Math.max(0, rawDelta * 0.42));
    pullY.set(resisted);
    setArmed(resisted >= TRIGGER_THRESHOLD);
  };

  const releasePull = async () => {
    if (!isPulling.current) return;
    isPulling.current = false;
    dragStartY.current = null;
    const current = pullY.get();

    if (current >= TRIGGER_THRESHOLD && !isRefreshing) {
      setArmed(false);
      animate(pullY, 48, { type: "spring", stiffness: 360, damping: 28 });
      await onRefresh();
      animate(pullY, 0, { type: "spring", stiffness: 320, damping: 26 });
    } else {
      setArmed(false);
      animate(pullY, 0, { type: "spring", stiffness: 380, damping: 28 });
    }
  };

  const handleTouchStart = (e: React.TouchEvent) => {
    if (window.scrollY > 1 || isRefreshing) return;
    dragStartY.current = e.touches[0].clientY;
    isPulling.current = true;
  };

  const handleTouchMove = (e: React.TouchEvent) => {
    if (dragStartY.current === null || window.scrollY > 1) return;
    const delta = e.touches[0].clientY - dragStartY.current;
    if (delta > 12) {
      applyPull(delta - 12);
    }
  };

  const iconKey = isRefreshing ? "refreshing" : armed ? "armed" : "idle";

  return (
    <div
      className="relative min-h-screen overflow-x-clip"
      onTouchStart={handleTouchStart}
      onTouchMove={handleTouchMove}
      onTouchEnd={() => void releasePull()}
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
