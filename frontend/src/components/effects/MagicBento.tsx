import { useEffect, useRef, useState, type ReactNode } from "react";
import { MagicSurface } from "./MagicSurface";
import "./MagicSurface.css";

export interface MagicBentoItem {
  id?: string | number;
  content: ReactNode;
  onClick?: () => void;
  active?: boolean;
  ariaLabel?: string;
  className?: string;
}

export interface MagicBentoProps {
  items: MagicBentoItem[];
  columns?: number;
  rowHeight?: number;
  gap?: number;
  radius?: number;
  glowColor?: string;
  enableBorderGlow?: boolean;
  enableSpotlight?: boolean;
  spotlightRadius?: number;
  clickEffect?: boolean;
  className?: string;
}

const MIN_CELL = 128;

/**
 * A compact, data-driven take on React Bits' Magic Bento.
 * The grid collapses from the requested column count down to 3, 2 then 1
 * columns based on the available width.
 */
export function MagicBento({
  items,
  columns = 4,
  rowHeight = 200,
  gap = 12,
  radius = 20,
  glowColor = "242, 212, 71",
  enableBorderGlow = true,
  enableSpotlight = true,
  spotlightRadius = 200,
  clickEffect = true,
  className = "",
}: MagicBentoProps) {
  const rootRef = useRef<HTMLDivElement>(null);
  const [cols, setCols] = useState(Math.max(1, columns));

  useEffect(() => {
    const element = rootRef.current;
    if (!element) return;

    const step = (count: number) =>
      count * MIN_CELL + Math.max(0, count - 1) * gap;

    const update = () => {
      const width = element.clientWidth;
      if (width >= step(columns)) setCols(columns);
      else if (width >= step(3)) setCols(3);
      else if (width >= step(2)) setCols(2);
      else setCols(1);
    };

    update();
    const observer = new ResizeObserver(update);
    observer.observe(element);
    return () => observer.disconnect();
  }, [columns, gap]);

  return (
    <div
      ref={rootRef}
      className={`magic-bento${className ? ` ${className}` : ""}`}
      style={{
        display: "grid",
        gridTemplateColumns: `repeat(${cols}, minmax(0, 1fr))`,
        gridAutoRows: `minmax(${rowHeight}px, auto)`,
        gap: `${gap}px`,
      }}
    >
      {items.map((item, index) => {
        const clickable = Boolean(item.onClick);
        const body = (
          <div
            className={`magic-bento__content h-full${item.className ? ` ${item.className}` : ""}`}
          >
            {item.content}
          </div>
        );

        return (
          <MagicSurface
            key={item.id ?? index}
            className="magic-bento__cell"
            radius={radius}
            glowColor={glowColor}
            spotlightRadius={spotlightRadius}
            enableBorderGlow={enableBorderGlow}
            enableSpotlight={enableSpotlight}
            clickEffect={clickEffect}
          >
            {clickable ? (
              <button
                type="button"
                onClick={item.onClick}
                aria-pressed={item.active}
                aria-label={item.ariaLabel}
                data-clickable=""
                className="magic-bento__card"
                style={{ borderRadius: `${radius}px` }}
              >
                {body}
              </button>
            ) : (
              <div className="magic-bento__card" style={{ borderRadius: `${radius}px` }}>
                {body}
              </div>
            )}
          </MagicSurface>
        );
      })}
    </div>
  );
}

export default MagicBento;
