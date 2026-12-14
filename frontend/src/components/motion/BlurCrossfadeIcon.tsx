import { AnimatePresence, motion } from "framer-motion";
import type { ReactNode } from "react";

interface BlurCrossfadeIconProps {
  iconKey: string;
  children: ReactNode;
  className?: string;
}

/**
 * Crossfades between icon states with a subtle Gaussian blur transition.
 * A single-cell grid overlays outgoing/incoming glyphs so both can blur
 * through each other without shifting layout.
 */
export function BlurCrossfadeIcon({
  iconKey,
  children,
  className = "",
}: BlurCrossfadeIconProps) {
  return (
    <span
      className={`inline-grid place-items-center leading-none ${className}`}
      aria-hidden="true"
    >
      <AnimatePresence initial={false}>
        <motion.span
          key={iconKey}
          initial={{ opacity: 0, scale: 0.96, filter: "blur(2px)" }}
          animate={{ opacity: 1, scale: 1, filter: "blur(0px)" }}
          exit={{ opacity: 0, scale: 0.96, filter: "blur(1px)" }}
          transition={{ duration: 0.14, ease: [0.23, 1, 0.32, 1] }}
          className="col-start-1 row-start-1 inline-flex items-center justify-center"
        >
          {children}
        </motion.span>
      </AnimatePresence>
    </span>
  );
}
