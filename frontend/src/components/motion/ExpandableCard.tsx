import { AnimatePresence, motion } from "framer-motion";
import { ChevronDown } from "lucide-react";
import { useId, type ReactNode } from "react";
import { MagicSurface } from "../effects/MagicSurface";

interface ExpandableCardProps {
  expanded: boolean;
  onToggle: () => void;
  header: ReactNode;
  children: ReactNode;
  className?: string;
  accentBorder?: boolean;
}

/**
 * Expands the exact clicked card smoothly in-place without warping borders or sibling cards.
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
    <MagicSurface radius={16} spotlightRadius={240} className="min-w-0 max-w-full">
      <div
        className={`min-w-0 max-w-full overflow-hidden rounded-2xl border transition-colors duration-200 ${
          expanded || accentBorder
            ? "border-[var(--color-accent)]/40 bg-[var(--color-paper-3)] shadow-none"
            : "border-[var(--color-rule)] bg-[var(--color-paper-2)] hover:border-[var(--border-line-strong)] hover:bg-[var(--color-paper-3)]"
        } ${className}`}
      >
        <button
          type="button"
          onClick={onToggle}
          id={headerId}
          aria-expanded={expanded}
          aria-controls={panelId}
          className="flex w-full cursor-pointer items-center justify-between gap-4 rounded-2xl px-5 py-3.5 text-left"
        >
          <div className="min-w-0 flex-1">{header}</div>

          <span
            className={`flex h-8 w-8 shrink-0 items-center justify-center rounded-lg border transition-colors ${
              expanded
                ? "border-[var(--color-accent)]/40 bg-[var(--color-accent)]/15 text-[var(--color-accent)]"
                : "border-[var(--color-rule)] bg-[var(--color-paper-3)] text-[var(--color-muted)]"
            }`}
          >
            <ChevronDown
              className={`h-4 w-4 transition-transform duration-200 ease-out ${
                expanded ? "rotate-180" : "rotate-0"
              }`}
            />
          </span>
        </button>

        <AnimatePresence initial={false}>
          {expanded && (
            <motion.div
              key="expanded-body"
              id={panelId}
              role="region"
              aria-labelledby={headerId}
              initial={{ height: 0, opacity: 0 }}
              animate={{
                height: "auto",
                opacity: 1,
                transition: { duration: 0.22, ease: [0.16, 1, 0.3, 1] },
              }}
              exit={{
                height: 0,
                opacity: 0,
                transition: { duration: 0.16, ease: [0.16, 1, 0.3, 1] },
              }}
              className="overflow-hidden"
            >
              <div className="border-t border-[var(--color-rule)] px-5 pb-5 pt-4">
                {children}
              </div>
            </motion.div>
          )}
        </AnimatePresence>
      </div>
    </MagicSurface>
  );
}
