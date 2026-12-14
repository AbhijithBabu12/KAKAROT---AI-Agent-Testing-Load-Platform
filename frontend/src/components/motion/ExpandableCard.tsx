import { AnimatePresence, motion } from "framer-motion";
import { ChevronDown } from "lucide-react";
import { useId, type ReactNode } from "react";
import { MagicSurface } from "../effects/MagicSurface";
import { BlurCrossfadeIcon } from "./BlurCrossfadeIcon";

interface ExpandableCardProps {
  expanded: boolean;
  onToggle: () => void;
  header: ReactNode;
  children: ReactNode;
  className?: string;
  accentBorder?: boolean;
}

/**
 * Expands the exact clicked element smoothly in-place using shared layout spring physics.
 */
export function ExpandableCard({
  expanded,
  onToggle,
  header,
  children,
  className = "",
  accentBorder = false,
}: ExpandableCardProps) {
  const panelId = useId();
  const headerId = useId();

  return (
    <MagicSurface radius={16} spotlightRadius={240}>
      <motion.div
        layout
        transition={{ type: "spring", stiffness: 360, damping: 32, mass: 0.85 }}
        className={`rounded-2xl border transition-colors duration-200 ${
          expanded || accentBorder
            ? "border-[var(--color-accent)]/40 bg-[var(--color-paper-3)] shadow-none"
            : "border-[var(--color-rule)] bg-[var(--color-paper-2)] hover:border-[var(--border-line-strong)] hover:bg-[var(--color-paper-3)]"
        } ${className}`}
      >
        <motion.button
          layout="position"
          type="button"
          onClick={onToggle}
          id={headerId}
          aria-expanded={expanded}
          aria-controls={panelId}
          className="flex w-full cursor-pointer items-center justify-between gap-4 rounded-2xl px-5 py-4 text-left"
        >
          <div className="min-w-0 flex-1">{header}</div>

          <span
            className={`flex h-8 w-8 shrink-0 items-center justify-center rounded-lg border transition-colors ${
              expanded
                ? "border-[var(--color-accent)]/40 bg-[var(--color-accent)]/15 text-[var(--color-accent)]"
                : "border-[var(--color-rule)] bg-[var(--color-paper-3)] text-[var(--color-muted)]"
            }`}
          >
            <BlurCrossfadeIcon iconKey={expanded ? "open" : "closed"}>
              <ChevronDown
                className={`h-4 w-4 transition-transform duration-200 ${
                  expanded ? "rotate-180" : "rotate-0"
                }`}
              />
            </BlurCrossfadeIcon>
          </span>
        </motion.button>

        <AnimatePresence initial={false}>
          {expanded && (
            <motion.div
              key="expanded-body"
              id={panelId}
              role="region"
              aria-labelledby={headerId}
              initial={{ opacity: 0, filter: "blur(2px)" }}
              animate={{
                opacity: 1,
                filter: "blur(0px)",
                transition: { duration: 0.2, ease: [0.23, 1, 0.32, 1] },
              }}
              exit={{
                opacity: 0,
                filter: "blur(1px)",
                transition: { duration: 0.12, ease: [0.23, 1, 0.32, 1] },
              }}
              className="border-t border-[var(--color-rule)] px-5 pb-5 pt-4"
            >
              {children}
            </motion.div>
          )}
        </AnimatePresence>
      </motion.div>
    </MagicSurface>
  );
}
