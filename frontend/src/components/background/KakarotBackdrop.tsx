import { lazy, Suspense } from "react";

const PatternWaves = lazy(() => import("./PatternWaves"));

export function KakarotBackdrop() {
  const palette = getComputedStyle(document.documentElement);
  const ink = palette.getPropertyValue("--color-ink-2").trim();
  const paper = palette.getPropertyValue("--color-paper").trim();

  return (
    <div
      className="pointer-events-none fixed inset-0 z-0 overflow-hidden bg-[var(--color-paper)]"
      aria-hidden="true"
    >
      <Suspense fallback={null}>
        <PatternWaves
          className="absolute inset-0 opacity-[0.2]"
          preset="silk"
          color={ink}
          backgroundColor={paper}
          fade="edges"
          interactive
          cursorSize={50}
          cursorStrength={0.6}
        />
      </Suspense>
    </div>
  );
}

export default KakarotBackdrop;
