import {
  useRef,
  useState,
  type CSSProperties,
  type PointerEvent as ReactPointerEvent,
  type ReactNode,
} from "react";
import "./MagicSurface.css";

interface Wave {
  key: number;
  x: number;
  y: number;
}

export interface MagicSurfaceProps {
  children: ReactNode;
  className?: string;
  style?: CSSProperties;
  /** Corner radius in pixels. Keep it in sync with the wrapped card. */
  radius?: number;
  /** RGB triple used for the halo, e.g. "163, 230, 53". */
  glowColor?: string;
  spotlightRadius?: number;
  enableBorderGlow?: boolean;
  enableSpotlight?: boolean;
  clickEffect?: boolean;
  disabled?: boolean;
}

const reducedMotion = () =>
  typeof window !== "undefined" &&
  window.matchMedia("(prefers-reduced-motion: reduce)").matches;

/**
 * Adds the Magic Bento interaction language to any existing box:
 * a cursor spotlight, a border that lights up near the pointer, and a
 * click wave that travels along the edge. It does not render a background
 * or border of its own, so existing card styling stays intact.
 */
export function MagicSurface({
  children,
  className = "",
  style,
  radius = 16,
  glowColor = "163, 230, 53",
  spotlightRadius = 200,
  enableBorderGlow = true,
  enableSpotlight = true,
  clickEffect = true,
  disabled = false,
}: MagicSurfaceProps) {
  const rootRef = useRef<HTMLDivElement>(null);
  const [wave, setWave] = useState<Wave | null>(null);

  const applyPoint = (x: number, y: number) => {
    const element = rootRef.current;
    if (!element) return;
    element.style.setProperty("--ms-x", `${x.toFixed(1)}px`);
    element.style.setProperty("--ms-y", `${y.toFixed(1)}px`);
  };

  const localPoint = (event: ReactPointerEvent<HTMLDivElement>) => {
    const rect = rootRef.current?.getBoundingClientRect();
    if (!rect) return { x: 0, y: 0 };
    return { x: event.clientX - rect.left, y: event.clientY - rect.top };
  };

  const handlePointerMove = (event: ReactPointerEvent<HTMLDivElement>) => {
    if (disabled) return;
    const point = localPoint(event);
    applyPoint(point.x, point.y);
  };

  const handlePointerEnter = (event: ReactPointerEvent<HTMLDivElement>) => {
    if (disabled) return;
    const element = rootRef.current;
    if (!element) return;
    const point = localPoint(event);
    applyPoint(point.x, point.y);
    element.style.setProperty("--ms-hot", "1");
    element.style.setProperty("--ms-near", "1");
  };

  const handlePointerLeave = () => {
    const element = rootRef.current;
    if (!element) return;
    element.style.setProperty("--ms-hot", "0");
    element.style.setProperty("--ms-near", "0");
  };

  const handlePointerDown = (event: ReactPointerEvent<HTMLDivElement>) => {
    if (disabled || !clickEffect || reducedMotion()) return;
    if (event.pointerType === "mouse" && event.button !== 0) return;
    const point = localPoint(event);
    applyPoint(point.x, point.y);
    setWave({ key: Date.now(), x: point.x, y: point.y });
  };

  const surfaceStyle = {
    "--ms-radius": `${radius}px`,
    "--ms-rgb": glowColor,
    "--ms-spot-size": `${spotlightRadius}px`,
    "--ms-border-size": `${Math.round(spotlightRadius * 0.55)}px`,
    ...style,
  } as CSSProperties;

  return (
    <div
      ref={rootRef}
      className={`magic-surface${className ? ` ${className}` : ""}`}
      style={surfaceStyle}
      onPointerMove={handlePointerMove}
      onPointerEnter={handlePointerEnter}
      onPointerLeave={handlePointerLeave}
      onPointerCancel={handlePointerLeave}
      onPointerDown={handlePointerDown}
    >
      {children}
      {enableSpotlight && <span className="magic-surface__light" aria-hidden="true" />}
      {enableBorderGlow && <span className="magic-surface__border" aria-hidden="true" />}
      {wave && (
        <span
          key={wave.key}
          className="magic-surface__wave"
          style={
            {
              "--ms-wx": `${wave.x.toFixed(1)}px`,
              "--ms-wy": `${wave.y.toFixed(1)}px`,
            } as CSSProperties
          }
          aria-hidden="true"
          onAnimationEnd={() => setWave(null)}
        />
      )}
    </div>
  );
}

export default MagicSurface;
