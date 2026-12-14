import { AnimatePresence, motion, useReducedMotion } from "framer-motion";
import { Check, Loader2 } from "lucide-react";
import { useEffect, useState, type ReactNode } from "react";
import { BlurCrossfadeIcon } from "./BlurCrossfadeIcon";

type ButtonVariant = "primary" | "neutral" | "danger" | "ghost";

interface PulseConfirmButtonProps {
  label: string;
  confirmLabel?: string;
  icon: ReactNode;
  confirmIcon?: ReactNode;
  onConfirm: () => void | Promise<void>;
  confirmStep?: boolean;
  loading?: boolean;
  disabled?: boolean;
  variant?: ButtonVariant;
  className?: string;
  type?: "button" | "submit";
}

const VARIANT_STYLES: Record<ButtonVariant, string> = {
  primary:
    "bg-[var(--color-accent)] text-[#0A0A0A] border border-[var(--color-accent)]/35 shadow-[0_4px_14px_rgba(163,230,53,0.16)] hover:bg-[#B4F03F]",
  neutral:
    "bg-[#E5E5E5]/12 text-[var(--color-ink)] border border-[#E5E5E5]/25 hover:bg-[#E5E5E5]/18",
  danger:
    "bg-[#F87171]/12 text-[#FCA5A5] border border-[#F87171]/30 hover:bg-[#F87171]/20",
  ghost:
    "bg-transparent text-[var(--color-muted)] border border-[var(--color-rule)] hover:text-[var(--color-ink)] hover:border-[rgba(255,255,255,0.32)]",
};

const PULSE_RING_COLOR: Record<ButtonVariant, string> = {
  primary: "border-[var(--color-accent)]",
  neutral: "border-[#E5E5E5]",
  danger: "border-[#F87171]",
  ghost: "border-[var(--color-accent)]",
};

/**
 * Interactive button with lime pulse confirmation ring and optional
 * two-step armed confirmation for impactful actions.
 */
export function PulseConfirmButton({
  label,
  confirmLabel = "Pulse again to confirm",
  icon,
  confirmIcon,
  onConfirm,
  confirmStep = false,
  loading = false,
  disabled = false,
  variant = "primary",
  className = "",
  type = "button",
}: PulseConfirmButtonProps) {
  const prefersReducedMotion = useReducedMotion();
  const [armed, setArmed] = useState(false);
  const [pulseCount, setPulseCount] = useState(0);
  const [justConfirmed, setJustConfirmed] = useState(false);

  useEffect(() => {
    if (!armed) return;
    const timer = window.setTimeout(() => setArmed(false), 3600);
    return () => window.clearTimeout(timer);
  }, [armed]);

  useEffect(() => {
    if (!justConfirmed) return;
    const timer = window.setTimeout(() => setJustConfirmed(false), 1200);
    return () => window.clearTimeout(timer);
  }, [justConfirmed]);

  const handleClick = async () => {
    if (disabled || loading) return;

    setPulseCount((c) => c + 1);

    if (confirmStep && !armed) {
      setArmed(true);
      return;
    }

    setArmed(false);
    setJustConfirmed(true);
    try {
      await onConfirm();
    } catch {
      setJustConfirmed(false);
    }
  };

  const activeIconKey = loading
    ? "loading"
    : justConfirmed
      ? "confirmed"
      : armed
        ? "armed"
        : "idle";

  const activeIcon = loading ? (
    <Loader2 className="h-4 w-4 animate-spin" />
  ) : justConfirmed ? (
    <Check className="h-4 w-4" />
  ) : armed && confirmIcon ? (
    confirmIcon
  ) : (
    icon
  );

  return (
    <motion.button
      type={type}
      disabled={disabled || loading}
      onClick={handleClick}
      aria-busy={loading}
      aria-label={armed ? confirmLabel : label}
      whileTap={disabled || loading ? undefined : { scale: 0.97 }}
      className={`relative inline-flex items-center justify-center gap-2 overflow-visible rounded-xl px-4 py-2.5 text-sm font-medium transition-colors duration-200 disabled:cursor-not-allowed disabled:opacity-45 cursor-pointer ${
        VARIANT_STYLES[variant]
      } ${armed ? "ring-2 ring-[var(--color-accent)] ring-offset-2 ring-offset-[var(--color-paper)]" : ""} ${className}`}
    >
      {/* Continuous subtle pulse halo while armed for confirmation */}
      <AnimatePresence>
        {armed && !loading && !prefersReducedMotion && (
          <motion.span
            key="armed-pulse"
            initial={{ opacity: 0.65, scale: 1 }}
            animate={{ opacity: [0.65, 0], scale: [1, 1.18] }}
            exit={{ opacity: 0 }}
            transition={{ duration: 1.15, repeat: Infinity, ease: "easeOut" }}
            className="pointer-events-none absolute inset-0 rounded-xl border-2 border-[var(--color-accent)]"
          />
        )}
      </AnimatePresence>

      {/* Single shockwave pulse on every click/confirm */}
      <AnimatePresence>
        {pulseCount > 0 && !prefersReducedMotion && (
          <motion.span
            key={`pulse-${pulseCount}`}
            initial={{ opacity: 0.7, scale: 0.98 }}
            animate={{ opacity: 0, scale: 1.12 }}
            exit={{ opacity: 0 }}
            transition={{ duration: 0.16, ease: [0.23, 1, 0.32, 1] }}
            className={`pointer-events-none absolute inset-0 rounded-xl border-2 ${PULSE_RING_COLOR[variant]}`}
          />
        )}
      </AnimatePresence>

      <BlurCrossfadeIcon iconKey={activeIconKey}>
        {activeIcon}
      </BlurCrossfadeIcon>

      <span className="whitespace-nowrap" aria-live="polite">
        {armed ? confirmLabel : label}
      </span>
    </motion.button>
  );
}
