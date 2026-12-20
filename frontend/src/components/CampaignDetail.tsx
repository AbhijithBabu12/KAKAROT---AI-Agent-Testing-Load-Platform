import { AnimatePresence, motion } from "framer-motion";
import {
  Activity,
  AlertTriangle,
  BarChart3,
  Bug,
  Check,
  CheckCircle2,
  CircleSlash,
  Copy,
  Cpu,
  Download,
  FileDown,
  FileText,
  Gauge,
  Globe,
  Lightbulb,
  Play,
  RotateCcw,
  Trash2,
  ShieldCheck,
  Square,
  UserRound,
  Users,
  Workflow,
  XCircle,
} from "lucide-react";
import { useEffect, useState } from "react";
import { kakarotApi } from "../api/client";
import type {
  CampaignPlanResponse,
  CampaignRecord,
  CampaignReportResponse,
  CampaignResultsResponse,
  CapacityProfile,
} from "../types/kakarot";
import { StatusBadge } from "./StatusBadge";
import { MagicSurface } from "./effects/MagicSurface";
import { BlurCrossfadeIcon } from "./motion/BlurCrossfadeIcon";
import { ExpandableCard } from "./motion/ExpandableCard";
import { PulseConfirmButton } from "./motion/PulseConfirmButton";

interface CampaignDetailProps {
  campaign: CampaignRecord;
  refreshTick: number;
  onActionComplete: () => Promise<void>;
  onDelete: (campaign: CampaignRecord) => Promise<void>;
}

const STAGES = [
  "discovery",
  "planning",
  "approval",
  "safety",
  "execution",
  "validation",
  "analysis",
] as const;

const RETRYABLE_STATUSES = new Set([
  "discovery_failed",
  "planning_failed",
  "execution_failed",
  "failed",
  "interrupted",
]);

const ACTIVE_STATUSES = new Set(["discovering", "approving", "executing"]);

export function CampaignDetail({
  campaign,
  refreshTick,
  onActionComplete,
  onDelete,
}: CampaignDetailProps) {
  const [activeTab, setActiveTab] = useState<"plan" | "execution" | "report">(
    "plan"
  );
  const [plan, setPlan] = useState<CampaignPlanResponse | null>(null);
  const [results, setResults] = useState<CampaignResultsResponse | null>(null);
  const [reportData, setReportData] = useState<CampaignReportResponse | null>(
    null
  );
  const [expandedScenario, setExpandedScenario] = useState<string | null>(null);
  const [expandedEndpoint, setExpandedEndpoint] = useState<string | null>(null);
  const [expandedCheck, setExpandedCheck] = useState<string | null>(null);
  const [actionLoading, setActionLoading] = useState<string | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);
  const [feedback, setFeedback] = useState("");
  const [copiedReport, setCopiedReport] = useState(false);

  useEffect(() => {
    let cancelled = false;
    const load = async () => {
      try {
        const [p, res, rep] = await Promise.all([
          kakarotApi.getPlan(campaign.id),
          kakarotApi.getResults(campaign.id),
          kakarotApi.getReport(campaign.id),
        ]);
        if (cancelled) return;
        setPlan(p);
        setResults(res);
        setReportData(rep);

        // Automatically switch tab when report lands
        if (rep.report && campaign.status === "completed") {
          setActiveTab((prev) => (prev === "plan" ? "report" : prev));
        }
      } catch {
        // Ignore transient polling fetch error
      }
    };
    void load();
    return () => {
      cancelled = true;
    };
  }, [campaign.id, campaign.status, campaign.updated_at, refreshTick]);

  const runAction = async (key: string, fn: () => Promise<unknown>) => {
    setActionError(null);
    setActionLoading(key);
    try {
      await fn();
      await onActionComplete();
    } catch (err) {
      setActionError(err instanceof Error ? err.message : "Action failed");
    } finally {
      setActionLoading(null);
    }
  };

  const handleCopyReport = async () => {
    if (!reportData?.report) return;
    await navigator.clipboard.writeText(
      JSON.stringify(reportData.report, null, 2)
    );
    setCopiedReport(true);
    window.setTimeout(() => setCopiedReport(false), 1800);
  };

  const handleDownloadJson = () => {
    if (!reportData?.report) return;
    const blob = new Blob([JSON.stringify(reportData.report, null, 2)], {
      type: "application/json",
    });
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    const slug =
      reportData.report.campaign_name
        .toLowerCase()
        .replace(/[^a-z0-9]+/g, "-")
        .replace(/^-|-$/g, "") || "campaign";
    link.href = url;
    link.download = `kakarot-report-${slug}.json`;
    link.click();
    URL.revokeObjectURL(url);
  };

  const handleDownloadPdf = async () => {
    if (!reportData?.report) return;
    const { downloadCampaignReportPdf } = await import("../utils/pdfReport");
    downloadCampaignReportPdf(
      campaign,
      reportData.report,
      results?.execution_results ?? null
    );
  };

  const stageStatus =
    reportData?.stage_status ??
    results?.stage_status ??
    plan?.stage_status ??
    {};

  const isActive = ACTIVE_STATUSES.has(campaign.status);
  const isRetryable = RETRYABLE_STATUSES.has(campaign.status);

  return (
    <div className="min-w-0 max-w-full space-y-5 overflow-hidden">
      {/* Stage progress ribbon */}
      <div className="grid grid-cols-2 gap-2 sm:grid-cols-4 lg:grid-cols-7">
        {STAGES.map((stage) => {
          const st = stageStatus[stage] ?? "pending";
          const isDone = ["completed", "approved", "placeholder_completed"].includes(
            st
          );
          const isFailed = ["failed", "blocked", "rejected"].includes(st);
          const isCurrent =
            campaign.current_stage === stage && isActive;

          return (
            <MagicSurface
              key={stage}
              className="h-full"
              radius={12}
              spotlightRadius={140}
            >
              <div
                className={`h-full rounded-xl border px-3 py-2 text-xs transition-colors ${
                  isCurrent
                    ? "border-[var(--color-accent)]/60 bg-[var(--color-accent)]/15 text-[var(--color-accent)]"
                    : isDone
                      ? "border-[var(--color-success)]/40 bg-[var(--color-success)]/10 text-[var(--color-success)]"
                      : isFailed
                        ? "border-[var(--color-error)]/45 bg-[var(--color-error)]/10 text-[var(--color-error)]"
                        : "border-[var(--color-rule)] bg-[var(--color-paper-2)] text-[var(--color-dim)]"
                }`}
              >
                <div className="text-[10px] opacity-80">
                  {stage}
                </div>
                <div className="mt-0.5 truncate font-medium capitalize">
                  {st.replace(/_/g, " ")}
                </div>
              </div>
            </MagicSurface>
          );
        })}
      </div>

      {/* Action bar */}
      <MagicSurface radius={12} spotlightRadius={220}>
        <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-[var(--color-rule)] bg-[var(--color-paper-3)] p-3.5">
        <div className="min-w-0 flex-1 space-y-0.5 text-xs [overflow-wrap:anywhere]">
          <div className="font-medium text-[var(--color-ink-2)]">
            Objective:{" "}
            <span className="font-normal text-[var(--color-muted)]">
              {campaign.target.objective}
            </span>
          </div>
          <div className="text-[11px] text-[var(--color-dim)]">
            {campaign.target.target_url}, {campaign.target.environment}, limits:{" "}
            {campaign.target.max_virtual_users} VUs /{" "}
            {campaign.target.max_requests_per_second} RPS /{" "}
            {campaign.target.max_duration_seconds}s
            {campaign.retry_count > 0 ? ` • retries: ${campaign.retry_count}` : ""}
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2.5">
          <PulseConfirmButton
            label="Delete campaign"
            confirmLabel="Confirm delete"
            icon={<Trash2 className="h-4 w-4" />}
            confirmStep
            variant="danger"
            loading={actionLoading === "delete"}
            onConfirm={() => runAction("delete", () => onDelete(campaign))}
          />

          {campaign.status === "created" && (
            <PulseConfirmButton
              label="Start Discovery"
              icon={<Play className="h-4 w-4" />}
              loading={actionLoading === "discover"}
              onConfirm={() =>
                runAction("discover", () => kakarotApi.startDiscovery(campaign.id))
              }
            />
          )}

          {campaign.status === "awaiting_approval" && (
            <>
              <input
                value={feedback}
                onChange={(e) => setFeedback(e.target.value)}
                placeholder="Optional approval note..."
                className="rounded-xl border border-[var(--color-rule)] bg-[var(--color-paper)] px-3 py-2 text-xs text-[var(--color-ink)] placeholder-[var(--color-dim)] outline-none focus:border-[var(--color-accent)]"
              />
              <PulseConfirmButton
                label="Approve & Execute"
                confirmLabel="Pulse again to launch"
                icon={<ShieldCheck className="h-4 w-4" />}
                confirmStep
                loading={actionLoading === "approve"}
                onConfirm={() =>
                  runAction("approve", () =>
                    kakarotApi.approveCampaign(campaign.id, {
                      approved: true,
                      feedback: feedback || null,
                    })
                  )
                }
              />
              <PulseConfirmButton
                label="Reject"
                confirmLabel="Confirm reject"
                icon={<XCircle className="h-4 w-4" />}
                confirmStep
                variant="danger"
                loading={actionLoading === "reject"}
                onConfirm={() =>
                  runAction("reject", () =>
                    kakarotApi.approveCampaign(campaign.id, {
                      approved: false,
                      feedback: feedback || "Rejected via dashboard",
                    })
                  )
                }
              />
            </>
          )}

          {isRetryable && (
            <PulseConfirmButton
              label="Retry from Checkpoint"
              confirmLabel="Pulse again to retry"
              icon={<RotateCcw className="h-4 w-4" />}
              confirmStep
              variant="neutral"
              loading={actionLoading === "retry"}
              onConfirm={() =>
                runAction("retry", () => kakarotApi.retryCampaign(campaign.id))
              }
            />
          )}

          {isActive && (
            <PulseConfirmButton
              label="Cancel Run"
              confirmLabel="Pulse again to cancel"
              icon={<Square className="h-4 w-4" />}
              confirmStep
              variant="danger"
              loading={actionLoading === "cancel"}
              onConfirm={() =>
                runAction("cancel", () => kakarotApi.cancelCampaign(campaign.id))
              }
            />
          )}
        </div>
        </div>
      </MagicSurface>

      {campaign.error && (
        <div className="dashboard-alert dashboard-alert--error rounded-xl border px-4 py-3 text-xs [overflow-wrap:anywhere]">
          Error: {campaign.error}
        </div>
      )}

      {actionError && (
        <div className="dashboard-alert dashboard-alert--error rounded-xl border px-4 py-2.5 text-xs [overflow-wrap:anywhere]">
          {actionError}
        </div>
      )}

      {/* Workspace sub-tabs */}
      <div className="flex flex-wrap gap-2 border-b border-[var(--color-rule)] pb-3">
        {(
          [
            { id: "plan", label: "App Map & Test Plan", icon: <Workflow className="h-4 w-4" /> },
            { id: "execution", label: "Safety & Load Telemetry", icon: <Gauge className="h-4 w-4" /> },
            { id: "report", label: "Validation & AI Report", icon: <FileText className="h-4 w-4" /> },
          ] as const
        ).map((tab) => (
          <button
            key={tab.id}
            type="button"
            onClick={() => setActiveTab(tab.id)}
            className={`inline-flex cursor-pointer items-center gap-2 rounded-xl px-3.5 py-2 text-xs font-medium transition ${
              activeTab === tab.id
                ? "border border-[var(--color-accent)]/45 bg-[var(--color-accent)]/18 text-[var(--color-ink)]"
                : "border border-transparent text-[var(--color-muted)] hover:bg-[var(--color-paper-2)] hover:text-[var(--color-ink)]"
            }`}
          >
            {tab.icon}
            {tab.label}
          </button>
        ))}
      </div>

      {/* TAB 1: PLAN & APP MAP */}
      <AnimatePresence mode="wait" initial={false}>
        {activeTab === "plan" && (
          <motion.div
            key="tab-plan"
            initial={{ opacity: 0, y: 6 }}
            animate={{ opacity: 1, y: 0 }}
            exit={{ opacity: 0, y: -4 }}
            transition={{ duration: 0.16, ease: [0.16, 1, 0.3, 1] }}
            className="space-y-4"
          >
          {plan?.application_map ? (
            <div className="space-y-3">
              {plan.application_map.discovery_summary && (
                <div className="rounded-xl border border-[var(--color-accent)]/25 bg-[var(--color-accent)]/8 px-4 py-3 text-xs leading-relaxed text-[var(--color-ink-2)]">
                  <span className="text-[10px] text-[var(--color-accent)]">
                    Discovery summary ·{" "}
                  </span>
                  {plan.application_map.discovery_summary}
                </div>
              )}
              <div className="grid min-w-0 gap-4 md:grid-cols-3">
              <div className="min-w-0 rounded-xl border border-[var(--color-rule)] bg-[var(--color-paper-2)] p-4">
                <div className="flex items-center gap-2 text-xs font-medium text-[var(--color-ink-2)]">
                  <Globe className="h-4 w-4 shrink-0 text-[var(--color-accent)]" />
                  Discovered Pages ({plan.application_map.pages.length})
                </div>
                <ul className="mt-2.5 space-y-1.5 text-xs text-[var(--color-muted)]">
                  {plan.application_map.pages.map((page, index) => (
                    <li
                      key={`${page.url}-${index}`}
                      className="truncate"
                      title={page.url}
                    >
                      • {page.url}
                    </li>
                  ))}
                  {plan.application_map.pages.length === 0 && (
                    <li className="text-[var(--color-dim)]">No pages recorded</li>
                  )}
                </ul>
              </div>

              <div className="min-w-0 rounded-xl border border-[var(--color-rule)] bg-[var(--color-paper-2)] p-4">
                <div className="flex items-center gap-2 text-xs font-medium text-[var(--color-ink-2)]">
                  <Activity className="h-4 w-4 shrink-0 text-[var(--color-accent)]" />
                  API &amp; WebSockets ({plan.application_map.api_endpoints.length + plan.application_map.websocket_connections.length})
                </div>
                <ul className="mt-2.5 space-y-1.5 text-xs text-[var(--color-muted)]">
                  {plan.application_map.api_endpoints.map((ep, idx) => (
                    <li key={`${ep.method}-${ep.path}-${idx}`} className="truncate" title={`${ep.method} ${ep.path}`}>
                      <span className="text-[var(--color-accent)]">{ep.method}</span> {ep.path}
                    </li>
                  ))}
                  {plan.application_map.websocket_connections.map((ws, idx) => (
                    <li
                      key={`${ws.url}-${idx}`}
                      className="truncate text-[var(--color-ink-2)]"
                      title={ws.url}
                    >
                      WS {ws.url}
                    </li>
                  ))}
                </ul>
              </div>

              <div className="min-w-0 rounded-xl border border-[var(--color-rule)] bg-[var(--color-paper-2)] p-4">
                <div className="flex items-center gap-2 text-xs font-medium text-[var(--color-ink-2)]">
                  <Users className="h-4 w-4 text-[var(--color-accent)]" />
                  Workload & Personas ({plan.personas.length})
                </div>
                {plan.workload_model ? (
                  <div className="mt-2.5 space-y-2 text-xs text-[var(--color-muted)]">
                    <div className="text-[var(--color-ink)]">
                      {plan.workload_model.total_virtual_users} VUs, {" "}
                      {plan.workload_model.target_requests_per_second} RPS, {" "}
                      {plan.workload_model.duration_seconds}s
                    </div>
                    {plan.workload_model.persona_allocations.map(
                      (alloc, index) => (
                        <div
                          key={`${alloc.persona_name}-${index}`}
                          className="flex items-center justify-between rounded-lg bg-[var(--color-paper-3)] px-2.5 py-1.5"
                        >
                        <span className="truncate text-[var(--color-ink-2)]">
                          {alloc.persona_name}
                        </span>
                        <span className="text-[11px] text-[var(--color-accent)]">
                          {alloc.virtual_users} VU • {alloc.requests_per_second} rps
                        </span>
                      </div>
                    ))}
                  </div>
                ) : (
                  <p className="mt-2.5 text-xs text-[var(--color-dim)]">
                    Workload model generated after planning.
                  </p>
                )}
              </div>
              </div>
            </div>
          ) : (
            <div className="rounded-xl border border-dashed border-[var(--color-rule)] p-6 text-center text-xs text-[var(--color-dim)]">
              Run Discovery to explore the target and build its ApplicationMap and Scenario Plan.
            </div>
          )}

          {plan && plan.personas.length > 0 && (
            <div className="space-y-2.5">
              <h4 className="font-display text-xs font-semibold text-[var(--color-ink-2)]">
                Behavioral Personas ({plan.personas.length})
              </h4>
              <div className="grid gap-3 md:grid-cols-2">
                {plan.personas.map((persona, index) => (
                  <div
                    key={`${persona.name}-${index}`}
                    className="rounded-xl border border-[var(--color-rule)] bg-[var(--color-paper-2)] p-4"
                  >
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <span className="flex items-center gap-2 text-sm font-medium text-[var(--color-ink)]">
                        <UserRound className="h-4 w-4 text-[var(--color-accent)]" />
                        {persona.name}
                      </span>
                      <span className="rounded-full border border-[var(--color-rule)] bg-[var(--color-paper-3)] px-2.5 py-0.5 text-[10px] text-[var(--color-ink-2)]">
                        {persona.persona_type}
                      </span>
                    </div>
                    <p className="mt-2 text-xs leading-relaxed text-[var(--color-muted)]">
                      {persona.description}
                    </p>
                    <div className="mt-2.5 flex flex-wrap gap-x-4 gap-y-1 text-[11px] text-[var(--color-dim)]">
                      <span>
                        VUs{" "}
                        <span className="text-[var(--color-accent)]">
                          {persona.target_virtual_users}
                        </span>
                      </span>
                      <span>
                        auth{" "}
                        <span className="text-[var(--color-ink-2)]">
                          {persona.authentication_required
                            ? "required"
                            : "none"}
                        </span>
                      </span>
                      <span>
                        role{" "}
                        <span className="text-[var(--color-ink-2)]">
                          {persona.credential_role || persona.role || "n/a"}
                        </span>
                      </span>
                    </div>
                    {persona.scenarios.length > 0 && (
                      <div className="mt-2 text-[11px] text-[var(--color-dim)]">
                        Scenarios: {persona.scenarios.join(" • ")}
                      </div>
                    )}
                  </div>
                ))}
              </div>
            </div>
          )}

          {plan && plan.workflow_dependencies.length > 0 && (
            <div className="rounded-xl border border-[var(--color-rule)] bg-[var(--color-paper-2)] p-4">
              <div className="flex items-center gap-2 text-xs font-medium text-[var(--color-ink-2)]">
                <Workflow className="h-4 w-4 text-[var(--color-accent)]" />
                Workflow Execution Order
              </div>
              <ol className="mt-2.5 space-y-1.5 text-xs text-[var(--color-muted)]">
                {[...plan.workflow_dependencies]
                  .sort((a, b) => a.execution_order - b.execution_order)
                  .map((dependency, index) => (
                    <li
                      key={`${dependency.workflow_name}-${index}`}
                      className="flex flex-wrap items-center gap-2"
                    >
                      <span className="flex h-5 w-5 items-center justify-center rounded-md border border-[var(--color-accent)]/35 bg-[var(--color-accent)]/12 text-[10px] text-[var(--color-accent)]">
                        {dependency.execution_order}
                      </span>
                      <span className="text-[var(--color-ink-2)]">
                        {dependency.workflow_name}
                      </span>
                      {dependency.depends_on.length > 0 && (
                        <span className="text-[11px] text-[var(--color-dim)]">
                          after {dependency.depends_on.join(", ")}
                        </span>
                      )}
                      {dependency.rationale && (
                        <span className="text-[11px] text-[var(--color-dim)]">
                          : {dependency.rationale}
                        </span>
                      )}
                    </li>
                  ))}
              </ol>
            </div>
          )}

          {plan?.planning_result &&
            plan.planning_result.rejected_scenarios.length > 0 && (
              <div className="dashboard-alert dashboard-alert--warning rounded-xl border p-4">
                <div className="flex items-center gap-2 text-xs font-medium text-[var(--color-warning)]">
                  <AlertTriangle className="h-4 w-4 shrink-0" />
                  Rejected by evidence grounding (
                  {plan.planning_result.rejected_scenarios.length})
                </div>
                <ul className="mt-2 space-y-1 text-xs text-[var(--color-ink-2)]">
                  {plan.planning_result.rejected_scenarios.map((item, index) => (
                    <li key={index}>• {item}</li>
                  ))}
                </ul>
              </div>
            )}

          {plan && plan.scenarios.length > 0 && (
            <div className="space-y-2.5">
              <h4 className="font-display text-xs font-semibold text-[var(--color-ink-2)]">
                Generated Scenarios ({plan.scenarios.length})
              </h4>
              {plan.scenarios.map((scenario, index) => (
                <ExpandableCard
                  key={`${scenario.name}-${index}`}
                  expanded={expandedScenario === scenario.name}
                  onToggle={() =>
                    setExpandedScenario((prev) =>
                      prev === scenario.name ? null : scenario.name
                    )
                  }
                  header={
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <div className="min-w-0">
                        <div className="font-medium text-sm text-[var(--color-ink)]">
                          {scenario.name}
                        </div>
                        <div className="truncate text-xs text-[var(--color-muted)]">
                          {scenario.description}
                        </div>
                      </div>
                      <div className="flex items-center gap-2">
                        <span className="rounded-full border border-[var(--color-rule)] bg-[var(--color-paper-3)] px-2.5 py-0.5 text-[11px] text-[var(--color-ink-2)]">
                          {scenario.scenario_type}
                        </span>
                        <span className="rounded-full border border-[var(--color-accent)]/35 bg-[var(--color-accent)]/12 px-2.5 py-0.5 text-[11px] text-[var(--color-accent)]">
                          {scenario.priority}
                        </span>
                      </div>
                    </div>
                  }
                >
                  <div className="grid gap-4 text-xs md:grid-cols-2">
                    <div className="space-y-2">
                      <div className="font-medium text-[var(--color-ink-2)]">Steps</div>
                      {scenario.steps.length > 0 ? (
                        <ol className="space-y-1.5 text-[var(--color-muted)]">
                          {scenario.steps.map((step, i) => (
                            <li
                              key={i}
                              className="rounded-lg bg-[var(--color-paper-2)] px-3 py-2"
                            >
                              <span className="text-[var(--color-accent)]">
                                {i + 1}. {(step.operation || "navigate").replace(/_/g, " ")}
                              </span>{" "}
                              : {step.description}
                              <div className="mt-0.5 text-[11px] text-[var(--color-dim)]">
                                Expected: {step.expected_result}
                              </div>
                              {step.selector && (
                                <div className="mt-1 text-[10px] text-[var(--color-dim)]">
                                  {step.selector}
                                  {step.credential_field
                                    ? ` · ${step.credential_field} credential`
                                    : step.value
                                      ? ` · ${step.value}`
                                      : ""}
                                </div>
                              )}
                            </li>
                          ))}
                        </ol>
                      ) : (
                        <div className="text-[var(--color-dim)]">
                          Expected outcome: {scenario.expected_outcome}
                        </div>
                      )}
                    </div>

                    <div className="space-y-2">
                      <div className="font-medium text-[var(--color-ink-2)]">
                        Grounding & Dependencies
                      </div>
                      <div className="space-y-1.5 rounded-lg bg-[var(--color-paper-2)] p-3 text-[11px] text-[var(--color-muted)]">
                        <div>
                          Persona:{" "}
                          <span className="text-[var(--color-ink-2)]">
                            {scenario.required_persona || "Any"}
                          </span>
                        </div>
                        <div>
                          Depends on:{" "}
                          <span className="text-[var(--color-ink-2)]">
                            {scenario.depends_on.join(", ") || "None"}
                          </span>
                        </div>
                        <div>
                          Endpoints:{" "}
                          <span className="text-[var(--color-accent)]">
                            {scenario.target_endpoints.join(", ") || "None"}
                          </span>
                        </div>
                        <div>
                          Evidence:{" "}
                          <span className="text-[var(--color-accent)]">
                            {scenario.source_evidence.join(", ")}
                          </span>
                        </div>
                      </div>
                    </div>
                  </div>
                </ExpandableCard>
              ))}
            </div>
          )}
          </motion.div>
        )}

        {/* TAB 2: SAFETY & EXECUTION */}
        {activeTab === "execution" && (
          <motion.div
            key="tab-execution"
            initial={{ opacity: 0, y: 6 }}
            animate={{ opacity: 1, y: 0 }}
            exit={{ opacity: 0, y: -4 }}
            transition={{ duration: 0.16, ease: [0.16, 1, 0.3, 1] }}
            className="space-y-4"
          >
          {results?.safety_result && (
            <div className="rounded-xl border border-[var(--color-rule)] bg-[var(--color-paper-2)] p-4">
              <div className="flex items-center justify-between">
                <div className="flex items-center gap-2 text-xs font-medium text-[var(--color-ink-2)]">
                  <ShieldCheck className="h-4 w-4 text-[var(--color-accent)]" />
                  Pre-Execution Safety Gate
                </div>
                <StatusBadge
                  status={results.safety_result.approved ? "approved" : "safety_blocked"}
                />
              </div>
              <div className="mt-2.5 flex flex-wrap gap-2">
                {results.safety_result.checks.map((c, index) => (
                  <span
                    key={`${c}-${index}`}
                    className="rounded-lg border border-[var(--color-success)]/45 bg-[var(--color-success)]/12 px-2.5 py-1 text-[11px] text-[var(--color-success)]"
                  >
                    ✓ {c}
                  </span>
                ))}
                {results.safety_result.violations.map((v, index) => (
                  <span
                    key={`${v}-${index}`}
                    className="rounded-lg border border-[var(--color-error)]/50 bg-[var(--color-error)]/12 px-2.5 py-1 text-[11px] text-[var(--color-error)]"
                  >
                    ✕ {v}
                  </span>
                ))}
              </div>
            </div>
          )}

          {results?.execution_results ? (
            <>
              <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-6">
                {[
                  { label: "Total Requests", value: results.execution_results.total_requests },
                  { label: "Throughput", value: `${results.execution_results.requests_per_second} RPS` },
                  { label: "p50 Latency", value: `${results.execution_results.p50_latency_ms} ms` },
                  { label: "p95 Latency", value: `${results.execution_results.p95_latency_ms} ms` },
                  { label: "p99 Latency", value: `${results.execution_results.p99_latency_ms} ms` },
                  { label: "Failed", value: results.execution_results.failed_requests },
                ].map((kpi) => (
                  <div
                    key={kpi.label}
                    className="rounded-xl border border-[var(--color-rule)] bg-[var(--color-paper-2)] p-3.5"
                  >
                    <div className="text-[11px] text-[var(--color-dim)]">{kpi.label}</div>
                    <div className="mt-1 text-lg font-semibold text-[var(--color-ink)]">
                      {kpi.value}
                    </div>
                  </div>
                ))}
              </div>

              <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-6">
                {[
                  { label: "Browser Runs", value: results.execution_results.browser_runs },
                  { label: "HTTP Requests", value: results.execution_results.http_requests },
                  { label: "WS Connections", value: results.execution_results.websocket_connections },
                  { label: "WS Messages", value: results.execution_results.websocket_messages },
                  { label: "Duration", value: `${results.execution_results.duration_seconds}s` },
                  { label: "Avg Latency", value: `${results.execution_results.avg_latency_ms} ms` },
                ].map((kpi) => (
                  <div
                    key={kpi.label}
                    className="rounded-xl border border-[var(--color-rule)] bg-[var(--color-paper-2)]/80 px-3.5 py-2.5"
                  >
                    <div className="text-[10px] text-[var(--color-dim)]">
                      {kpi.label}
                    </div>
                    <div className="mt-0.5 text-sm font-medium text-[var(--color-ink-2)]">
                      {kpi.value}
                    </div>
                  </div>
                ))}
              </div>

              {results.execution_results.capacity_profile && (
                <CapacityProfileSection
                  capacity={results.execution_results.capacity_profile}
                />
              )}

              {Object.keys(results.execution_results.status_code_counts).length >
                0 && (
                <div className="flex flex-wrap items-center gap-2 rounded-xl border border-[var(--color-rule)] bg-[var(--color-paper-2)] px-4 py-3">
                  <span className="flex items-center gap-1.5 text-xs text-[var(--color-ink-2)]">
                    <BarChart3 className="h-3.5 w-3.5 text-[var(--color-accent)]" />
                    Status &amp; action breakdown
                  </span>
                  {Object.entries(results.execution_results.status_code_counts)
                    .sort(([a], [b]) => a.localeCompare(b))
                    .map(([code, count]) => {
                      const numeric = Number(code);
                      const isErr = code === "error" || numeric >= 500;
                      const isWarn = !isErr && numeric >= 400;
                      const tone = isErr
                        ? "border-[var(--color-error)]/60 bg-[var(--color-error)]/10 text-[var(--color-error)]"
                        : isWarn
                          ? "border-[var(--color-warning)]/60 bg-[var(--color-warning)]/10 text-[var(--color-warning)]"
                          : "border-[var(--color-success)]/50 bg-[var(--color-success)]/10 text-[var(--color-success)]";
                      return (
                        <span
                          key={code}
                          className={`rounded-lg border px-2.5 py-1 text-[11px] font-medium ${tone}`}
                        >
                          {code === "ui_ok" ? "UI OK" : code} × {count}
                        </span>
                      );
                    })}
                </div>
              )}

              {results.execution_results.errors.length > 0 && (
                <div className="dashboard-alert dashboard-alert--error rounded-xl border p-4">
                  <div className="flex items-center gap-2 text-xs font-medium text-[var(--color-error)]">
                    <Bug className="h-4 w-4 shrink-0" />
                    Worker errors ({results.execution_results.errors.length})
                  </div>
                  <ul className="mt-2 space-y-1 text-[11px] text-[var(--color-ink-2)]">
                    {results.execution_results.errors
                      .slice(0, 8)
                      .map((error, index) => (
                        <li key={index} className="break-words">
                          • {error}
                        </li>
                      ))}
                    {results.execution_results.errors.length > 8 && (
                      <li className="text-[var(--color-muted)]">
                        + {results.execution_results.errors.length - 8} more
                      </li>
                    )}
                  </ul>
                </div>
              )}

              <div className="space-y-2.5">
                <h4 className="font-display text-xs font-semibold text-[var(--color-ink-2)]">
                  Endpoint Telemetry
                </h4>
                {Object.entries(results.execution_results.endpoint_metrics).map(
                  ([endpoint, metrics]) => (
                    <ExpandableCard
                      key={endpoint}
                      expanded={expandedEndpoint === endpoint}
                      onToggle={() =>
                        setExpandedEndpoint((prev) =>
                          prev === endpoint ? null : endpoint
                        )
                      }
                      header={
                        <div className="flex flex-wrap items-center justify-between gap-2">
                          <span className="text-xs text-[var(--color-ink)]">
                            {endpoint}
                          </span>
                          <span className="text-xs text-[var(--color-accent)]">
                            {metrics.total_requests} req • p95 {metrics.p95_latency_ms}ms
                          </span>
                        </div>
                      }
                    >
                      <div className="grid grid-cols-2 gap-3 text-xs sm:grid-cols-4">
                        <div className="rounded-lg bg-[var(--color-paper-2)] p-2.5">
                          <div className="text-[var(--color-dim)]">Succeeded</div>
                          <div className="mt-0.5 text-[var(--color-accent)]">
                            {metrics.successful_requests}
                          </div>
                        </div>
                        <div className="rounded-lg bg-[var(--color-paper-2)] p-2.5">
                          <div className="text-[var(--color-dim)]">Failed</div>
                          <div className="mt-0.5 text-[var(--color-accent)]">
                            {metrics.failed_requests}
                          </div>
                        </div>
                        <div className="rounded-lg bg-[var(--color-paper-2)] p-2.5">
                          <div className="text-[var(--color-dim)]">Avg Latency</div>
                          <div className="mt-0.5 text-[var(--color-ink-2)]">
                            {metrics.avg_latency_ms} ms
                          </div>
                        </div>
                        <div className="rounded-lg bg-[var(--color-paper-2)] p-2.5">
                          <div className="text-[var(--color-dim)]">p95 Latency</div>
                          <div className="mt-0.5 text-[var(--color-accent)]">
                            {metrics.p95_latency_ms} ms
                          </div>
                        </div>
                      </div>
                    </ExpandableCard>
                  )
                )}
              </div>
            </>
          ) : (
            <div className="rounded-xl border border-dashed border-[var(--color-rule)] p-6 text-center text-xs text-[var(--color-dim)]">
              Execution telemetry appears after approving the campaign plan.
            </div>
          )}
          </motion.div>
        )}

        {/* TAB 3: VALIDATION & REPORT */}
        {activeTab === "report" && (
          <motion.div
            key="tab-report"
            initial={{ opacity: 0, y: 6 }}
            animate={{ opacity: 1, y: 0 }}
            exit={{ opacity: 0, y: -4 }}
            transition={{ duration: 0.16, ease: [0.16, 1, 0.3, 1] }}
            className="space-y-4"
          >
          {reportData?.report ? (
            (() => {
              const report = reportData.report;
              const snapshot = report.metrics_snapshot as Record<string, unknown>;
              const capacity =
                results?.execution_results?.capacity_profile ??
                (snapshot?.capacity_profile as CapacityProfile | undefined) ??
                null;
              const totalReq = Number(
                snapshot?.total_requests ??
                  results?.execution_results?.total_requests ??
                  0
              );
              const okReq = Number(
                snapshot?.successful_requests ??
                  results?.execution_results?.successful_requests ??
                  0
              );
              const successRate =
                totalReq > 0 ? ((okReq / totalReq) * 100).toFixed(1) : "0.0";
              const p50Ms = Number(
                snapshot?.p50_latency_ms ??
                  results?.execution_results?.p50_latency_ms ??
                  0
              );
              const p95Ms = Number(
                snapshot?.p95_latency_ms ??
                  results?.execution_results?.p95_latency_ms ??
                  0
              );
              const passedChecks = reportData.validation_results?.passed_checks ?? 0;
              const totalChecks = reportData.validation_results?.total_checks ?? 0;

              return (
            <>
              <MagicSurface radius={16} spotlightRadius={240}>
                <div className="rounded-2xl border border-[var(--color-rule)] bg-[var(--color-paper-2)] p-5">
                  <div className="flex flex-wrap items-start justify-between gap-4">
                    <div className="max-w-2xl space-y-2">
                      <div className="flex flex-wrap items-center gap-2.5">
                        <Cpu className="h-4 w-4 text-[var(--color-accent)]" />
                        <span className="font-display text-base font-semibold text-[var(--color-ink)]">
                          Campaign Health &amp; Capacity Report
                        </span>
                        <StatusBadge status={report.overall_verdict} />
                      </div>
                      <p className="text-sm leading-relaxed text-[var(--color-ink-2)]">
                        {report.executive_summary}
                      </p>
                    </div>

                    <div className="flex flex-wrap items-center gap-2">
                      <PulseConfirmButton
                        label="Export PDF"
                        icon={<FileDown className="h-3.5 w-3.5" />}
                        variant="primary"
                        onConfirm={handleDownloadPdf}
                        className="px-3.5 py-1.5 text-xs"
                      />
                      <PulseConfirmButton
                        label="Download JSON"
                        icon={<Download className="h-3.5 w-3.5" />}
                        variant="neutral"
                        onConfirm={handleDownloadJson}
                        className="px-3 py-1.5 text-xs"
                      />
                      <PulseConfirmButton
                        label={copiedReport ? "Copied" : "Copy JSON"}
                        icon={
                          <BlurCrossfadeIcon iconKey={copiedReport ? "done" : "copy"}>
                            {copiedReport ? (
                              <Check className="h-3.5 w-3.5 text-[var(--color-accent)]" />
                            ) : (
                              <Copy className="h-3.5 w-3.5" />
                            )}
                          </BlurCrossfadeIcon>
                        }
                        variant="neutral"
                        onConfirm={handleCopyReport}
                        className="px-3 py-1.5 text-xs"
                      />
                    </div>
                  </div>

                  {/* At-a-glance KPI strip */}
                  <div className="mt-5 grid grid-cols-2 gap-3 lg:grid-cols-4">
                    <div className="rounded-xl border border-[var(--color-rule)] bg-[var(--color-paper)]/70 p-3.5">
                      <div className="text-[11px] text-[var(--color-dim)]">
                        Safe Concurrent Users
                      </div>
                      <div className="mt-1 text-lg font-semibold text-[var(--color-accent)]">
                        {capacity
                          ? `${capacity.recommended_max_concurrent_users} users`
                          : `${campaign.target.max_virtual_users} tested`}
                      </div>
                      <div className="mt-0.5 text-[11px] text-[var(--color-muted)]">
                        {capacity?.breaking_point_users
                          ? `Slowdown started at ${capacity.breaking_point_users} users`
                          : "Handled load cleanly"}
                      </div>
                    </div>

                    <div className="rounded-xl border border-[var(--color-rule)] bg-[var(--color-paper)]/70 p-3.5">
                      <div className="text-[11px] text-[var(--color-dim)]">
                        Action Success Rate
                      </div>
                      <div className="mt-1 text-lg font-semibold text-[var(--color-ink)]">
                        {successRate}%
                      </div>
                      <div className="mt-0.5 text-[11px] text-[var(--color-muted)]">
                        {okReq} of {totalReq} checks succeeded
                      </div>
                    </div>

                    <div className="rounded-xl border border-[var(--color-rule)] bg-[var(--color-paper)]/70 p-3.5">
                      <div className="text-[11px] text-[var(--color-dim)]">
                        Response Speed
                      </div>
                      <div className="mt-1 text-lg font-semibold text-[var(--color-ink)]">
                        {p50Ms.toFixed(0)} ms
                      </div>
                      <div className="mt-0.5 text-[11px] text-[var(--color-muted)]">
                        95th percentile: {p95Ms.toFixed(0)} ms
                      </div>
                    </div>

                    <div className="rounded-xl border border-[var(--color-rule)] bg-[var(--color-paper)]/70 p-3.5">
                      <div className="text-[11px] text-[var(--color-dim)]">
                        Reliability Gates
                      </div>
                      <div className="mt-1 text-lg font-semibold text-[var(--color-ink)]">
                        {passedChecks} / {totalChecks}
                      </div>
                      <div className="mt-0.5 text-[11px] text-[var(--color-muted)]">
                        {passedChecks === totalChecks
                          ? "All automated gates passed"
                          : `${totalChecks - passedChecks} gate(s) need attention`}
                      </div>
                    </div>
                  </div>
                </div>
              </MagicSurface>

              {capacity && <CapacityProfileSection capacity={capacity} />}

              <div className="grid gap-4 md:grid-cols-2">
                <div className="rounded-2xl border border-[var(--color-rule)] bg-[var(--color-paper-2)] p-4 text-xs">
                  <div className="flex items-center gap-2 font-display text-sm font-semibold text-[var(--color-ink)]">
                    <CheckCircle2 className="h-4 w-4 text-[var(--color-accent)]" />
                    What Happened (Key Findings)
                  </div>
                  <ul className="mt-3 space-y-2 leading-relaxed text-[var(--color-ink-2)]">
                    {report.key_findings.map((item, i) => (
                      <li key={i} className="flex gap-2">
                        <span className="text-[var(--color-accent)]">•</span>
                        <span>{item}</span>
                      </li>
                    ))}
                  </ul>
                </div>

                <div className="rounded-2xl border border-[var(--color-rule)] bg-[var(--color-paper-2)] p-4 text-xs">
                  <div className="flex items-center gap-2 font-display text-sm font-semibold text-[var(--color-accent)]">
                    <Lightbulb className="h-4 w-4" />
                    What To Fix Next (Recommendations)
                  </div>
                  <ul className="mt-3 space-y-2 leading-relaxed text-[var(--color-ink-2)]">
                    {report.recommendations.map((item, i) => (
                      <li key={i} className="flex gap-2">
                        <span className="text-[var(--color-accent)]">•</span>
                        <span>{item}</span>
                      </li>
                    ))}
                  </ul>
                </div>
              </div>

              <div className="grid gap-4 md:grid-cols-2">
                <div className="rounded-2xl border border-[var(--color-rule)] bg-[var(--color-paper-2)] p-4 text-xs">
                  <div className="flex items-center gap-2 font-display text-sm font-semibold text-[var(--color-warning)]">
                    <AlertTriangle className="h-4 w-4" />
                    Slowdowns Found (Bottlenecks)
                  </div>
                  {report.bottlenecks.length > 0 ? (
                    <ul className="mt-3 space-y-2 leading-relaxed text-[var(--color-muted)]">
                      {report.bottlenecks.map((item, i) => (
                        <li key={i} className="flex gap-2">
                          <span>•</span>
                          <span>{item}</span>
                        </li>
                      ))}
                    </ul>
                  ) : (
                    <p className="mt-3 text-[var(--color-dim)]">
                      No bottlenecks detected in this run.
                    </p>
                  )}
                </div>

                <div className="rounded-2xl border border-[var(--color-rule)] bg-[var(--color-paper-2)] p-4 text-xs">
                  <div className="flex items-center gap-2 font-display text-sm font-semibold text-[var(--color-error)]">
                    <Bug className="h-4 w-4" />
                    Why Failures Occurred (Root Causes)
                  </div>
                  {report.root_causes.length > 0 ? (
                    <ul className="mt-3 space-y-2 leading-relaxed text-[var(--color-muted)]">
                      {report.root_causes.map((item, i) => (
                        <li key={i} className="flex gap-2">
                          <span>•</span>
                          <span>{item}</span>
                        </li>
                      ))}
                    </ul>
                  ) : (
                    <p className="mt-3 text-[var(--color-dim)]">
                      No root-cause regressions identified.
                    </p>
                  )}
                </div>
              </div>

              {reportData.validation_results && (
                <div className="space-y-2.5">
                  <h4 className="font-display text-xs font-semibold text-[var(--color-ink-2)]">
                    Automated Validation Gates (
                    {reportData.validation_results.passed_checks}/
                    {reportData.validation_results.total_checks} passed)
                  </h4>

                  <div className="flex flex-wrap items-center gap-2">
                    <span className="rounded-lg border border-[var(--color-rule)] bg-[var(--color-paper-2)] px-2.5 py-1 text-[11px] text-[var(--color-muted)]">
                      error rate{" "}
                      <span className="text-[var(--color-ink-2)]">
                        {(reportData.validation_results.error_rate * 100).toFixed(
                          2
                        )}
                        %
                      </span>
                    </span>
                    <span className="rounded-lg border border-[var(--color-rule)] bg-[var(--color-paper-2)] px-2.5 py-1 text-[11px] text-[var(--color-muted)]">
                      server errors{" "}
                      <span
                        className={
                          reportData.validation_results.server_error_count > 0
                            ? "text-[var(--color-error)]"
                            : "text-[var(--color-muted)]"
                        }
                      >
                        {reportData.validation_results.server_error_count}
                      </span>
                    </span>
                    {reportData.validation_results.failed_scenarios.length >
                      0 && (
                      <span className="inline-flex items-center gap-1.5 rounded-lg border border-[var(--color-error)] bg-[var(--color-paper-2)] px-2.5 py-1 text-[11px] text-[var(--color-error)]">
                        <CircleSlash className="h-3 w-3" />
                        {reportData.validation_results.failed_scenarios.length}{" "}
                        failed scenarios
                      </span>
                    )}
                    {reportData.validation_results.slow_endpoints.length > 0 && (
                      <span className="inline-flex items-center gap-1.5 rounded-lg border border-[var(--color-warning)] bg-[var(--color-paper-2)] px-2.5 py-1 text-[11px] text-[var(--color-warning)]">
                        <Gauge className="h-3 w-3" />
                        {reportData.validation_results.slow_endpoints.length}{" "}
                        slow endpoints
                      </span>
                    )}
                  </div>

                  {reportData.validation_results.checks.map((check, index) => (
                    <ExpandableCard
                      key={`${check.check_name}-${index}`}
                      expanded={expandedCheck === check.check_name}
                      onToggle={() =>
                        setExpandedCheck((prev) =>
                          prev === check.check_name ? null : check.check_name
                        )
                      }
                      header={
                        <div className="flex flex-wrap items-center justify-between gap-2">
                          <div className="flex items-center gap-2.5">
                            <span
                              className={`h-2.5 w-2.5 rounded-full ${
                                check.passed ? "bg-[var(--color-success)]" : "bg-[var(--color-error)]"
                              }`}
                            />
                            <span className="text-xs text-[var(--color-ink)]">
                              {check.check_name}
                            </span>
                          </div>
                          <span className="text-[11px] text-[var(--color-muted)]">
                            {check.category} • {check.severity}
                          </span>
                        </div>
                      }
                    >
                      <div className="space-y-1.5 text-xs text-[var(--color-muted)]">
                        <p>{check.details}</p>
                        <div className="flex flex-wrap gap-4 text-[11px]">
                          <span>
                            Observed:{" "}
                            <span className="text-[var(--color-ink-2)]">
                              {check.observed_value || "n/a"}
                            </span>
                          </span>
                          <span>
                            Expected:{" "}
                            <span className="text-[var(--color-accent)]">
                              {check.expected_value || "n/a"}
                            </span>
                          </span>
                        </div>
                      </div>
                    </ExpandableCard>
                  ))}
                </div>
              )}

              <details className="rounded-xl border border-[var(--color-rule)] bg-[var(--color-paper-2)] p-4 text-xs">
                <summary className="cursor-pointer select-none font-medium text-[var(--color-ink-2)]">
                  Technical Metrics JSON (Raw Snapshot)
                </summary>
                <pre className="mt-3 max-h-64 overflow-auto rounded-lg bg-[var(--color-paper)] p-3 text-[10px] leading-relaxed text-[var(--color-muted)]">
                  {JSON.stringify(report.metrics_snapshot, null, 2)}
                </pre>
              </details>
            </>
              );
            })()
          ) : (
            <div className="rounded-xl border border-dashed border-[var(--color-rule)] p-6 text-center text-xs text-[var(--color-dim)]">
              Validation assertions and the final AI report appear once execution completes.
            </div>
          )}
          </motion.div>
        )}
      </AnimatePresence>
    </div>
  );
}

function CapacityProfileSection({ capacity }: { capacity: CapacityProfile }) {
  const maxP95 = Math.max(
    1000,
    ...capacity.stages.map((stage) => stage.p95_latency_ms || 0)
  );

  return (
    <div className="rounded-2xl border border-[var(--color-rule)] bg-[var(--color-paper-2)] p-5">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <div className="flex items-center gap-2">
            <Users className="h-4 w-4 text-[var(--color-accent)]" />
            <h4 className="font-display text-sm font-semibold text-[var(--color-ink)]">
              Concurrent User Capacity &amp; Breaking Point
            </h4>
          </div>
          <p className="mt-1 text-xs text-[var(--color-muted)]">
            {capacity.capacity_verdict}
          </p>
        </div>

        <div className="flex flex-wrap gap-2 text-[11px]">
          <span className="rounded-lg border border-[var(--color-accent)]/40 bg-[var(--color-paper)] px-2.5 py-1 text-[var(--color-accent)]">
            Safe limit: {capacity.recommended_max_concurrent_users} users
          </span>
          <span className="rounded-lg border border-[var(--color-rule)] bg-[var(--color-paper)] px-2.5 py-1 text-[var(--color-ink-2)]">
            Max tested: {capacity.max_tested_users} users
          </span>
          {capacity.breaking_point_users ? (
            <span className="rounded-lg border border-[var(--color-error)]/50 bg-[var(--color-paper)] px-2.5 py-1 text-[var(--color-error)]">
              Degraded at {capacity.breaking_point_users} users
            </span>
          ) : (
            <span className="rounded-lg border border-[var(--color-success)]/50 bg-[var(--color-paper)] px-2.5 py-1 text-[var(--color-success)]">
              No breaking point hit
            </span>
          )}
        </div>
      </div>

      {capacity.stages.length > 0 && (
        <div className="mt-4 space-y-2">
          {capacity.stages.map((stage) => {
            const barWidth = Math.min(
              100,
              Math.max(4, (stage.p95_latency_ms / maxP95) * 100)
            );
            return (
              <div
                key={stage.virtual_users}
                className="rounded-xl border border-[var(--color-rule)] bg-[var(--color-paper)]/70 px-3.5 py-2.5 text-xs"
              >
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="flex items-center gap-2">
                    <span
                      className={`h-2 w-2 rounded-full ${
                        stage.passed
                          ? "bg-[var(--color-success)]"
                          : "bg-[var(--color-error)]"
                      }`}
                    />
                    <span className="font-medium text-[var(--color-ink)]">
                      {stage.virtual_users} concurrent user
                      {stage.virtual_users === 1 ? "" : "s"}
                    </span>
                  </div>
                  <div className="flex flex-wrap items-center gap-3 text-[11px] text-[var(--color-muted)]">
                    <span>{stage.total_requests} req</span>
                    <span>{stage.requests_per_second} RPS</span>
                    <span>p95 {stage.p95_latency_ms} ms</span>
                    <span>errors {(stage.error_rate * 100).toFixed(1)}%</span>
                    <span
                      className={`font-medium ${
                        stage.passed
                          ? "text-[var(--color-success)]"
                          : "text-[var(--color-error)]"
                      }`}
                    >
                      {stage.passed ? "SMOOTH" : "DEGRADED"}
                    </span>
                  </div>
                </div>
                <div className="mt-2 h-1.5 w-full overflow-hidden rounded-full bg-[var(--color-paper-2)]">
                  <div
                    className={`h-full rounded-full ${
                      stage.passed
                        ? "bg-[var(--color-accent)]"
                        : "bg-[var(--color-error)]"
                    }`}
                    style={{ width: `${barWidth}%` }}
                  />
                </div>
              </div>
            );
          })}
        </div>
      )}
    </div>
  );
}
