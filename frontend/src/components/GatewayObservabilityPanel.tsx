import { Cpu, Zap } from "lucide-react";
import { useState } from "react";
import type { LLMObservabilityResponse } from "../types/kakarot";
import { StatusBadge } from "./StatusBadge";
import { MagicSurface } from "./effects/MagicSurface";
import { ExpandableCard } from "./motion/ExpandableCard";

interface GatewayObservabilityPanelProps {
  observability: LLMObservabilityResponse | null;
}

export function GatewayObservabilityPanel({
  observability,
}: GatewayObservabilityPanelProps) {
  const [expanded, setExpanded] = useState(false);
  const providers = Object.values(observability?.health ?? {});

  return (
    <ExpandableCard
      expanded={expanded}
      onToggle={() => setExpanded((prev) => !prev)}
      header={
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-3">
            <span className="flex h-9 w-9 items-center justify-center rounded-xl border border-[var(--color-rule)] bg-[var(--color-paper-3)] text-[var(--color-ink-2)]">
              <Cpu className="h-4 w-4" />
            </span>
            <div>
              <div className="font-display text-sm font-semibold text-[var(--color-ink)]">
                LLM Gateway & Circuit Breakers
              </div>
              <div className="text-xs text-[var(--color-muted)]">
                {providers.length > 0
                  ? `${providers.filter((p) => p.is_available).length}/${providers.length} providers available • ${observability?.request_metrics.total_requests ?? 0} gateway requests`
                  : "No provider telemetry loaded yet"}
              </div>
            </div>
          </div>

          <div className="flex flex-wrap gap-1.5">
            {providers.map((p) => (
              <span
                key={p.provider}
                className="inline-flex items-center gap-1 rounded-full border border-[var(--color-rule)] bg-[var(--color-paper-2)] px-2.5 py-0.5 text-[11px] text-[var(--color-ink-2)]"
              >
                <span
                  className={`h-1.5 w-1.5 rounded-full ${
                    p.circuit_state === "closed"
                      ? "bg-[var(--color-success)]"
                      : p.circuit_state === "half_open"
                        ? "bg-[var(--color-warning)]"
                        : "bg-[var(--color-error)]"
                  }`}
                />
                {p.provider}
              </span>
            ))}
          </div>
        </div>
      }
    >
      {observability ? (
        <div className="gateway-content">
          <div className="gateway-metrics">
            {[
              {
                label: "Gateway calls",
                value: observability.request_metrics.total_requests,
              },
              {
                label: "Successful",
                value: observability.request_metrics.successful_requests,
              },
              {
                label: "Failed",
                value: observability.request_metrics.failed_requests,
              },
              {
                label: "Fallbacks",
                value: observability.request_metrics.total_fallbacks,
              },
              {
                label: "Avg latency",
                value: `${observability.request_metrics.average_latency_ms} ms`,
              },
              {
                label: "Provider attempts",
                value: observability.request_metrics.total_provider_attempts,
              },
            ].map((metric) => (
              <MagicSurface
                key={metric.label}
                radius={12}
                spotlightRadius={140}
              >
                <div className="h-full">
                  <div className="metric-label text-xs text-[var(--color-muted)]">
                    {metric.label}
                  </div>
                  <div className="metric-value mt-1 text-sm font-medium text-[var(--color-ink)]">
                    {metric.value}
                  </div>
                </div>
              </MagicSurface>
            ))}
          </div>

          <div className="gateway-providers">
            {providers.map((status) => {
              const metric = observability.provider_metrics[status.provider];
              return (
                <MagicSurface
                  key={status.provider}
                  radius={12}
                  spotlightRadius={160}
                >
                  <div className="h-full space-y-3">
                  <div className="flex items-center justify-between">
                    <span className="flex items-center gap-1.5 text-xs font-semibold text-[var(--color-ink)]">
                      <Zap className="h-3.5 w-3.5 text-[var(--color-accent)]" />
                      {status.provider}
                    </span>
                    <StatusBadge status={status.circuit_state} />
                  </div>

                  {metric && (
                    <div className="grid grid-cols-2 gap-2 text-[11px] text-[var(--color-muted)]">
                      <div>
                        Calls:{" "}
                        <span className="text-[var(--color-ink)]">
                          {metric.total_requests}
                        </span>
                      </div>
                      <div>
                        Avg:{" "}
                        <span className="text-[var(--color-accent)]">
                          {metric.average_latency_ms}ms
                        </span>
                      </div>
                      <div>
                        Tokens:{" "}
                        <span className="text-[var(--color-ink-2)]">
                          {metric.total_tokens}
                        </span>
                      </div>
                      <div>
                        Fallbacks:{" "}
                        <span className="text-[var(--color-ink-2)]">
                          {metric.fallback_count}
                        </span>
                      </div>
                    </div>
                  )}

                  <div className="flex flex-wrap gap-x-3 gap-y-1 border-t border-[var(--color-rule)] pt-2 text-[10px] text-[var(--color-dim)]">
                    <span>
                      ok <span className="text-[var(--color-success)]">{status.success_count}</span>
                    </span>
                    <span>
                      fail <span className={status.failure_count > 0 ? "text-[var(--color-error)]" : "text-[var(--color-muted)]"}>{status.failure_count}</span>
                    </span>
                    <span>
                      availability{" "}
                      <span
                        className={
                          status.is_available
                            ? "text-[var(--color-success)]"
                            : "text-[var(--color-warning)]"
                        }
                      >
                        {status.is_available ? "ready" : "limited"}
                      </span>
                    </span>
                    {status.cooldown_remaining > 0 && (
                      <span className="text-[var(--color-accent)]">
                        cooldown {Math.ceil(status.cooldown_remaining)}s
                      </span>
                    )}
                  </div>
                  </div>
                </MagicSurface>
              );
            })}
          </div>
        </div>
      ) : (
        <p className="text-xs text-[var(--color-dim)]">
          Start the FastAPI backend to inspect live provider metrics.
        </p>
      )}
    </ExpandableCard>
  );
}
