import {
  AlertTriangle,
  CheckCircle2,
  Clock,
  Loader2,
  PauseCircle,
  ShieldAlert,
  XCircle,
} from "lucide-react";
import { BlurCrossfadeIcon } from "./motion/BlurCrossfadeIcon";

interface StatusBadgeProps {
  status: string;
}

export function StatusBadge({ status }: StatusBadgeProps) {
  const normalized = status.toLowerCase();

  let style = "status-badge--neutral";
  let icon = <Clock className="h-3.5 w-3.5" />;

  if (["discovering", "executing", "approving", "running"].includes(normalized)) {
    style = "status-badge--active";
    icon = <Loader2 className="h-3.5 w-3.5 animate-spin" />;
  } else if (["completed", "approved", "pass", "closed"].includes(normalized)) {
    style = "status-badge--success";
    icon = <CheckCircle2 className="h-3.5 w-3.5" />;
  } else if (normalized === "awaiting_approval") {
    style = "status-badge--neutral";
    icon = <PauseCircle className="h-3.5 w-3.5 text-[var(--color-accent)]" />;
  } else if (["degraded", "interrupted", "half_open"].includes(normalized)) {
    style = "status-badge--warning";
    icon = <AlertTriangle className="h-3.5 w-3.5" />;
  } else if (normalized === "safety_blocked") {
    style = "status-badge--warning";
    icon = <ShieldAlert className="h-3.5 w-3.5" />;
  } else if (
    normalized.includes("fail") ||
    ["rejected", "open"].includes(normalized)
  ) {
    style = "status-badge--error";
    icon = <XCircle className="h-3.5 w-3.5" />;
  }

  return (
    <span
      className={`status-badge inline-flex items-center gap-1.5 rounded-full border px-2.5 py-1 text-xs font-medium ${style}`}
    >
      <BlurCrossfadeIcon iconKey={normalized}>{icon}</BlurCrossfadeIcon>
      <span>{status.replace(/_/g, " ")}</span>
    </span>
  );
}
