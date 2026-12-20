import { AnimatePresence, MotionConfig, motion } from "framer-motion";
import type { Session } from "@supabase/supabase-js";
import {
  Activity,
  AlertTriangle,
  CheckCircle2,
  Clock3,
  Gauge,
  KeyRound,
  Layers,
  LogOut,
  RefreshCw,
  Search,
  ServerCrash,
  ShieldCheck,
  X,
} from "lucide-react";
import {
  useCallback,
  useDeferredValue,
  useEffect,
  useMemo,
  useRef,
  useState,
} from "react";
import { ApiError, kakarotApi, setStoredApiKey } from "./api/client";
import { AuthGate } from "./components/AuthGate";
import { CampaignDetail } from "./components/CampaignDetail";
import { CreateCampaignForm } from "./components/CreateCampaignForm";
import { GatewayObservabilityPanel } from "./components/GatewayObservabilityPanel";
import { StatusBadge } from "./components/StatusBadge";
import { KakarotBackdrop } from "./components/background/KakarotBackdrop";
import { MagicBento } from "./components/effects/MagicBento";
import { ExpandableCard } from "./components/motion/ExpandableCard";
import { PulseConfirmButton } from "./components/motion/PulseConfirmButton";
import { RubberBandRefresh } from "./components/motion/RubberBandRefresh";
import { isSupabaseEnabled, supabase } from "./lib/supabase";
import type {
  CampaignRecord,
  LLMObservabilityResponse,
  TargetConfig,
  TestAccountInput,
} from "./types/kakarot";

const ACTIVE_STATUSES = new Set(["discovering", "approving", "executing"]);
const FAILED_STATUSES = new Set([
  "discovery_failed",
  "planning_failed",
  "execution_failed",
  "failed",
  "interrupted",
  "rejected",
  "safety_blocked",
]);

type CampaignFilter = "all" | "active" | "approval" | "completed" | "issues";

const FILTER_OPTIONS: Array<{ id: CampaignFilter; label: string }> = [
  { id: "all", label: "All" },
  { id: "active", label: "Running" },
  { id: "approval", label: "Awaiting approval" },
  { id: "completed", label: "Completed" },
  { id: "issues", label: "Needs attention" },
];

function isFailureStatus(status: string) {
  return FAILED_STATUSES.has(status) || status.includes("fail");
}

function matchesFilter(campaign: CampaignRecord, filter: CampaignFilter) {
  switch (filter) {
    case "active":
      return ACTIVE_STATUSES.has(campaign.status);
    case "approval":
      return campaign.status === "awaiting_approval";
    case "completed":
      return campaign.status === "completed";
    case "issues":
      return isFailureStatus(campaign.status);
    default:
      return true;
  }
}

function matchesSearch(campaign: CampaignRecord, query: string) {
  if (!query) return true;
  const haystack = [
    campaign.name,
    campaign.status,
    campaign.current_stage,
    campaign.target.name,
    campaign.target.target_url,
    campaign.target.objective,
  ]
    .join(" ")
    .toLowerCase();
  return haystack.includes(query);
}

function SkeletonCard() {
  return (
    <div
      className="rounded-2xl border border-[var(--color-rule)] bg-[var(--color-paper-2)]/70 p-5"
    >
      <div className="flex items-center justify-between gap-4">
        <div className="w-full space-y-2.5">
          <div className="skeleton h-4 w-52 rounded-full" />
          <div className="skeleton h-3 w-72 max-w-full rounded-full" />
        </div>
        <div className="skeleton h-8 w-8 shrink-0 rounded-lg" />
      </div>
    </div>
  );
}

export function App() {
  const [campaigns, setCampaigns] = useState<CampaignRecord[]>([]);
  const [observability, setObservability] =
    useState<LLMObservabilityResponse | null>(null);
  const [expandedCampaignId, setExpandedCampaignId] = useState<string | null>(
    null
  );
  const [createdCampaignId, setCreatedCampaignId] = useState<string | null>(null);
  const [isRefreshing, setIsRefreshing] = useState(false);
  const [hasLoadedOnce, setHasLoadedOnce] = useState(false);
  const [refreshTick, setRefreshTick] = useState(0);
  const [errorBanner, setErrorBanner] = useState<string | null>(null);
  const [authRequired, setAuthRequired] = useState(false);
  const [apiKeyDraft, setApiKeyDraft] = useState("");
  const [session, setSession] = useState<Session | null>(null);
  const [authReady, setAuthReady] = useState(!isSupabaseEnabled);
  const [authInitError, setAuthInitError] = useState<string | null>(null);
  const [filter, setFilter] = useState<CampaignFilter>("all");
  const [searchQuery, setSearchQuery] = useState("");
  const [lastSyncedAt, setLastSyncedAt] = useState<Date | null>(null);
  const searchRef = useRef<HTMLInputElement>(null);

  const ensureAnonymousSession = useCallback(async () => {
    if (!supabase) return;
    setAuthInitError(null);
    const { data: existing } = await supabase.auth.getSession();
    if (existing.session) {
      setSession(existing.session);
      setAuthReady(true);
      return;
    }

    const { data, error } = await supabase.auth.signInAnonymously();
    if (error) {
      const msg = error.message.toLowerCase().includes("anonymous")
        ? "Enable 'Allow anonymous sign-ins' in Supabase → Authentication → Sign In / Providers so users can enter without logging in."
        : error.message;
      setAuthInitError(msg);
      setAuthReady(true);
      return;
    }
    setSession(data.session);
    setAuthReady(true);
  }, []);

  useEffect(() => {
    if (!supabase) return;
    let active = true;

    void (async () => {
      if (!active) return;
      await ensureAnonymousSession();
    })();

    const { data: sub } = supabase.auth.onAuthStateChange((_event, nextSession) => {
      if (!active) return;
      setSession(nextSession);
      setAuthReady(true);
      if (nextSession) {
        setAuthInitError(null);
      } else {
        setCampaigns([]);
        setObservability(null);
      }
    });

    return () => {
      active = false;
      sub.subscription.unsubscribe();
    };
  }, [ensureAnonymousSession]);

  const loadDashboard = useCallback(async (silent = false) => {
    if (isSupabaseEnabled && !session) return;
    if (!silent) setIsRefreshing(true);
    try {
      const [list, obs] = await Promise.all([
        kakarotApi.listCampaigns(),
        kakarotApi.observability().catch(() => null),
      ]);
      setCampaigns(list);
      setObservability(obs);
      setErrorBanner(null);
      setAuthRequired(false);
      setLastSyncedAt(new Date());
      setRefreshTick((t) => t + 1);
      setExpandedCampaignId((current) => current ?? list[0]?.id ?? null);
    } catch (err) {
      setAuthRequired(err instanceof ApiError && err.status === 401);
      setErrorBanner(
        err instanceof Error
          ? err.message
          : "Cannot reach Kakarot API at http://127.0.0.1:8000"
      );
    } finally {
      if (!silent) setIsRefreshing(false);
      setHasLoadedOnce(true);
    }
  }, [session]);

  useEffect(() => {
    if (authReady && (!isSupabaseEnabled || session)) {
      void loadDashboard();
    }
  }, [authReady, session, loadDashboard]);

  useEffect(() => {
    const onKeyDown = (event: KeyboardEvent) => {
      if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === "k") {
        event.preventDefault();
        searchRef.current?.focus();
      }
      if (event.key === "Escape" && document.activeElement === searchRef.current) {
        setSearchQuery("");
        searchRef.current?.blur();
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, []);

  const stats = useMemo(() => {
    return {
      total: campaigns.length,
      active: campaigns.filter((c) => ACTIVE_STATUSES.has(c.status)).length,
      awaiting: campaigns.filter((c) => c.status === "awaiting_approval").length,
      completed: campaigns.filter((c) => c.status === "completed").length,
      issues: campaigns.filter((c) => isFailureStatus(c.status)).length,
    };
  }, [campaigns]);

  const hasActiveCampaign = stats.active > 0;

  // Auto-poll while any campaign is executing in background
  useEffect(() => {
    if (!hasActiveCampaign) return;
    const timer = window.setInterval(() => {
      void loadDashboard(true);
    }, 2500);
    return () => window.clearInterval(timer);
  }, [hasActiveCampaign, loadDashboard]);

  const deferredSearch = useDeferredValue(searchQuery);
  const filteredCampaigns = useMemo(() => {
    const query = deferredSearch.trim().toLowerCase();
    return [...campaigns]
      .filter(
        (campaign) =>
          matchesFilter(campaign, filter) && matchesSearch(campaign, query)
      )
      .sort(
        (a, b) =>
          new Date(b.updated_at).getTime() - new Date(a.updated_at).getTime()
      );
  }, [campaigns, filter, deferredSearch]);

  const handleCreateCampaign = async (payload: {
    name: string;
    target: TargetConfig;
    test_accounts?: TestAccountInput[];
  }) => {
    const created = await kakarotApi.createCampaign(payload);
    setFilter("all");
    setSearchQuery("");
    setCreatedCampaignId(created.id);
    setExpandedCampaignId(created.id);
    await loadDashboard();
  };

  const handleDeleteCampaign = async (campaign: CampaignRecord) => {
    await kakarotApi.deleteCampaign(campaign.id);
    setCampaigns((current) => current.filter((item) => item.id !== campaign.id));
    setExpandedCampaignId((current) =>
      current === campaign.id ? null : current
    );
  };

  const statTiles = [
    {
      id: "all" as const,
      label: "Campaigns",
      value: stats.total,
      hint: "recorded runs",
      icon: <Layers className="h-4 w-4" />,
      accent: "text-[var(--color-accent)]",
    },
    {
      id: "active" as const,
      label: "Active",
      value: stats.active,
      hint: "executing now",
      icon: <Activity className="h-4 w-4" />,
      accent: "text-[var(--color-accent)]",
    },
    {
      id: "approval" as const,
      label: "Awaiting approval",
      value: stats.awaiting,
      hint: "human gate",
      icon: <ShieldCheck className="h-4 w-4" />,
      accent: "text-[var(--color-ink-2)]",
    },
    {
      id: "completed" as const,
      label: "Completed",
      value: stats.completed,
      hint: "with reports",
      icon: <CheckCircle2 className="h-4 w-4" />,
      accent: "text-[var(--color-accent)]",
    },
    {
      id: "issues" as const,
      label: "Needs attention",
      value: stats.issues,
      hint: "failed or blocked",
      icon: <AlertTriangle className="h-4 w-4" />,
      accent: "text-[var(--color-error)]",
    },
  ];

  const handleSignOut = async () => {
    if (supabase) {
      await supabase.auth.signOut();
    }
    setStoredApiKey("");
  };

  if (isSupabaseEnabled && !authReady) {
    return (
      <MotionConfig reducedMotion="user">
        <>
          <KakarotBackdrop />
          <div className="relative z-10 flex min-h-screen items-center justify-center text-xs text-[var(--color-muted)]">
            Restoring Kakarot session...
          </div>
        </>
      </MotionConfig>
    );
  }

  if (isSupabaseEnabled && !session) {
    return (
      <MotionConfig reducedMotion="user">
        <>
          <KakarotBackdrop />
          <AuthGate
            initialError={authInitError}
            onRetryAnonymous={ensureAnonymousSession}
          />
        </>
      </MotionConfig>
    );
  }

  return (
    <MotionConfig reducedMotion="user">
      <>
      <KakarotBackdrop />
      <RubberBandRefresh onRefresh={loadDashboard} isRefreshing={isRefreshing}>
        <div className="dashboard-shell relative z-10 mx-auto px-4 pb-16 pt-8 sm:px-6 lg:px-8">
          {/* Top Header */}
          <header className="dashboard-header mb-7 flex flex-wrap items-center justify-between gap-4 border-b border-[var(--color-rule)] pb-6">
            <div className="flex items-center gap-4">
              <h1 className="m-0 leading-none">
                <img
                  src="/kakarot-logo.png"
                  alt="Kakarot"
                  draggable={false}
                  className="h-10 w-auto select-none sm:h-12"
                />
              </h1>
              <span className="hidden h-10 w-px bg-[var(--color-rule)] sm:block" />
              <div className="hidden sm:block">
                <p className="max-w-[17rem] text-xs leading-snug text-[var(--color-muted)]">
                  Autonomous AI testing &amp; deterministic load platform
                </p>
                <div className="mt-1.5 flex items-center gap-2 text-[10px] text-[var(--color-dim)]">
                  <span className="h-1 w-1 rounded-full bg-[var(--color-accent)]" />
                  Agentic QA console / v0.1.0
                </div>
              </div>
            </div>

            <div className="flex flex-wrap items-center gap-2.5">
              <AnimatePresence>
                {hasActiveCampaign && (
                  <motion.span
                    initial={{ opacity: 0, scale: 0.92 }}
                    animate={{ opacity: 1, scale: 1 }}
                    exit={{ opacity: 0, scale: 0.92 }}
                    className="inline-flex items-center gap-2 rounded-full border border-[var(--color-accent)]/35 bg-[var(--color-accent)]/10 px-3 py-1.5 text-[11px] text-[var(--color-accent)]"
                  >
                    <span className="relative flex h-2 w-2">
                      <span className="absolute inline-flex h-full w-full animate-ping rounded-full bg-[var(--color-accent)] opacity-60" />
                      <span className="relative inline-flex h-2 w-2 rounded-full bg-[var(--color-accent)]" />
                    </span>
                    Live, polling every 2.5 seconds
                  </motion.span>
                )}
              </AnimatePresence>

              <PulseConfirmButton
                label="Refresh"
                icon={<RefreshCw className="h-4 w-4" />}
                loading={isRefreshing}
                variant="neutral"
                onConfirm={loadDashboard}
              />

              {session?.user?.email && (
                <>
                  <span className="hidden rounded-full border border-[var(--color-rule)] bg-[var(--color-paper-2)] px-3 py-1.5 text-xs text-[var(--color-ink-2)] sm:inline-block">
                    {session.user.email}
                  </span>
                  <PulseConfirmButton
                    label="Sign out"
                    icon={<LogOut className="h-4 w-4" />}
                    variant="ghost"
                    onConfirm={handleSignOut}
                  />
                </>
              )}
            </div>
          </header>

          {errorBanner && (
            <motion.div
              initial={{ opacity: 0, y: -6 }}
              animate={{ opacity: 1, y: 0 }}
              className="dashboard-alert dashboard-alert--error mb-5 flex flex-wrap items-center justify-between gap-3 rounded-2xl border px-4 py-3 text-xs"
            >
              <div className="flex items-center gap-3">
                {authRequired ? (
                  <KeyRound className="h-4 w-4 shrink-0" />
                ) : (
                  <ServerCrash className="h-4 w-4 shrink-0" />
                )}
                <span>
                  {authRequired && isSupabaseEnabled
                    ? `${errorBanner} Verify SUPABASE_URL and SUPABASE_JWT_SECRET on the backend, or sign in again.`
                    : authRequired
                      ? `${errorBanner} Enter your Kakarot backend API key (APP_API_KEY) to unlock this workspace.`
                      : `${errorBanner} — Start the FastAPI server (uvicorn app.main:app --reload) and click Refresh.`}
                </span>
              </div>

              {authRequired && !isSupabaseEnabled ? (
                <form
                  onSubmit={(event) => {
                    event.preventDefault();
                    setStoredApiKey(apiKeyDraft);
                    setApiKeyDraft("");
                    void loadDashboard();
                  }}
                  className="flex flex-wrap items-center gap-2"
                >
                  <input
                    type="password"
                    value={apiKeyDraft}
                    onChange={(event) => setApiKeyDraft(event.target.value)}
                    placeholder="Paste APP_API_KEY..."
                    className="rounded-lg border border-[var(--color-rule)] bg-[var(--color-paper)] px-3 py-1.5 text-xs text-[var(--color-ink)] outline-none focus:border-[var(--color-accent)]"
                  />
                  <PulseConfirmButton
                    type="submit"
                    label="Unlock"
                    icon={<KeyRound className="h-3.5 w-3.5" />}
                    variant="primary"
                    onConfirm={() => {}}
                    className="px-3 py-1.5 text-xs"
                  />
                </form>
              ) : (
                <PulseConfirmButton
                  label="Retry"
                  icon={<RefreshCw className="h-3.5 w-3.5" />}
                  variant="danger"
                  onConfirm={loadDashboard}
                  className="px-3 py-1.5 text-xs"
                />
              )}
            </motion.div>
          )}

          <main className="dashboard-main">
            {/* KPI overview */}
            <section className="dashboard-overview" aria-label="Campaign overview">
              <MagicBento
                columns={5}
                rowHeight={104}
                gap={10}
                radius={16}
                spotlightRadius={180}
                items={statTiles.map((tile) => {
                  const isActive = filter === tile.id;
                  return {
                    id: tile.id,
                    active: isActive,
                    ariaLabel: `${tile.label}: ${tile.value}`,
                    onClick: () =>
                      setFilter((current) =>
                        current === tile.id ? "all" : tile.id
                      ),
                    content: (
                      <div
                        data-active={isActive || undefined}
                        className={`relative flex h-full flex-col justify-between overflow-hidden rounded-2xl border p-4 text-left transition-colors ${
                          isActive
                            ? "border-[var(--color-accent)]/55 bg-[var(--color-accent)]/12 shadow-[0_8px_30px_rgba(163,230,53,0.16)]"
                            : "border-[var(--color-rule)] bg-[var(--color-paper-2)]/75 hover:border-[var(--border-line-strong)] hover:bg-[var(--color-paper-3)]/85"
                        }`}
                      >
                        <div className="flex items-center justify-between gap-2">
                          <span className="text-[11px] font-medium text-[var(--color-dim)]">
                            {tile.label}
                          </span>
                          <span className={tile.accent}>{tile.icon}</span>
                        </div>
                        <div>
                          <div className="mt-2 font-display text-2xl font-semibold tabular-nums text-[var(--color-ink)]">
                            {tile.value}
                          </div>
                          <div className="mt-0.5 text-[10px] text-[var(--color-dim)]">
                            {tile.hint}
                          </div>
                        </div>
                        {isActive && (
                          <motion.span
                            layoutId="kpi-active-underline"
                            className="absolute inset-x-3 bottom-0 h-0.5 rounded-full bg-[var(--color-accent)]"
                          />
                        )}
                      </div>
                    ),
                  };
                })}
              />
            </section>

            <div className="workspace-grid">
            <div className="dashboard-sidebar">
              <CreateCampaignForm onCreate={handleCreateCampaign} />
            </div>

            {/* Campaign List (click any card to expand that exact element in place) */}
            <section className="campaign-list space-y-3">
              <div className="flex flex-wrap items-end justify-between gap-3">
                <div>
                  <h2 className="flex items-center gap-2 font-display text-sm font-semibold text-[var(--color-ink-2)]">
                    <span className="h-1.5 w-1.5 rounded-[2px] bg-[var(--color-accent)]" />
                    Testing Campaigns
                  </h2>
                  <p className="mt-1 text-xs text-[var(--color-dim)]">
                    Click a campaign to expand its plan, load telemetry, and report.
                    {lastSyncedAt && (
                      <span className="ml-1.5 text-[var(--color-muted)]">
                        Last sync {lastSyncedAt.toLocaleTimeString()}
                      </span>
                    )}
                  </p>
                </div>

                <div className="relative w-full max-w-xs">
                  <Search className="pointer-events-none absolute left-3 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-[var(--color-dim)]" />
                  <input
                    ref={searchRef}
                    value={searchQuery}
                    onChange={(event) => setSearchQuery(event.target.value)}
                    placeholder="Search campaigns…"
                    aria-label="Search campaigns"
                    className="w-full rounded-xl border border-[var(--color-rule)] bg-[var(--color-paper-3)]/90 py-2 pl-9 pr-16 text-xs text-[var(--color-ink)] placeholder-[var(--color-dim)] outline-none transition focus:border-[var(--color-accent)] focus:ring-2 focus:ring-[var(--color-accent)]/20"
                  />
                  {searchQuery ? (
                    <button
                      type="button"
                      onClick={() => setSearchQuery("")}
                      aria-label="Clear search"
                      className="absolute right-2 top-1/2 flex h-6 w-6 -translate-y-1/2 cursor-pointer items-center justify-center rounded-md text-[var(--color-dim)] hover:bg-[var(--color-paper-3)] hover:text-[var(--color-ink-2)]"
                    >
                      <X className="h-3.5 w-3.5" />
                    </button>
                  ) : (
                    <kbd className="pointer-events-none absolute right-2.5 top-1/2 -translate-y-1/2 rounded border border-[var(--color-rule)] bg-[var(--color-paper)] px-1.5 py-0.5 text-[10px] text-[var(--color-dim)]">
                      ⌘K
                    </kbd>
                  )}
                </div>
              </div>

              <div className="flex flex-wrap items-center gap-1.5">
                {FILTER_OPTIONS.map((option) => {
                  const count = campaigns.filter((campaign) =>
                    matchesFilter(campaign, option.id)
                  ).length;
                  const selected = filter === option.id;
                  return (
                    <button
                      key={option.id}
                      type="button"
                      onClick={() => setFilter(option.id)}
                      className={`inline-flex cursor-pointer items-center gap-1.5 rounded-full border px-3 py-1.5 text-[11px] font-medium transition ${
                        selected
                          ? "border-[var(--color-accent)]/50 bg-[var(--color-accent)]/15 text-[var(--color-accent)]"
                          : "border-[var(--color-rule)] bg-[var(--color-paper-2)]/70 text-[var(--color-muted)] hover:border-[var(--border-line-strong)] hover:text-[var(--color-ink)]"
                      }`}
                    >
                      {option.label}
                      <span
                        className={`rounded-full px-1.5 py-0.5 text-[10px] ${
                          selected
                            ? "bg-[var(--color-accent)]/25 text-[var(--color-accent)]"
                            : "bg-[var(--color-paper-3)] text-[var(--color-dim)]"
                        }`}
                      >
                        {count}
                      </span>
                    </button>
                  );
                })}
              </div>

              {!hasLoadedOnce ? (
                <div className="space-y-3">
                  <SkeletonCard />
                  <SkeletonCard />
                </div>
              ) : campaigns.length === 0 ? (
                <div
                  className="rounded-2xl border border-dashed border-[var(--color-rule)] bg-[var(--color-paper-2)]/60 p-10 text-center"
                >
                  <Gauge className="mx-auto h-7 w-7 text-[var(--color-accent)]" />
                  <p className="mt-3 font-display text-sm font-medium text-[var(--color-ink-2)]">
                    No campaigns created yet
                  </p>
                  <p className="mx-auto mt-1 max-w-md text-xs text-[var(--color-dim)]">
                    Expand &ldquo;Launch New Testing Campaign&rdquo; above to
                    configure a target and start your first workflow.
                  </p>
                </div>
              ) : filteredCampaigns.length === 0 ? (
                <div className="rounded-2xl border border-dashed border-[var(--color-rule)] bg-[var(--color-paper-2)]/60 p-8 text-center text-xs text-[var(--color-dim)]">
                  No campaigns match{" "}
                  <span className="text-[var(--color-ink-2)]">
                    {searchQuery ? `"${searchQuery}"` : FILTER_OPTIONS.find((f) => f.id === filter)?.label}
                  </span>
                  .{" "}
                  <button
                    type="button"
                    onClick={() => {
                      setFilter("all");
                      setSearchQuery("");
                    }}
                    className="cursor-pointer font-medium text-[var(--color-accent)] hover:text-[var(--color-accent)]"
                  >
                    Clear filters
                  </button>
                </div>
              ) : (
                <div className="campaign-list-items">
                  {filteredCampaigns.map((campaign) => {
                    const isExpanded = expandedCampaignId === campaign.id;
                    const isNewCampaign = createdCampaignId === campaign.id;
                    return (
                      <motion.div
                        key={campaign.id}
                        initial={isNewCampaign ? { opacity: 0, y: 8 } : false}
                        animate={{ opacity: 1, y: 0 }}
                        transition={{ duration: 0.18, ease: [0.23, 1, 0.32, 1] }}
                        onAnimationComplete={() => {
                          if (isNewCampaign) {
                            setCreatedCampaignId((current) =>
                              current === campaign.id ? null : current
                            );
                          }
                        }}
                      >
                      <ExpandableCard
                        expanded={isExpanded}
                        onToggle={() =>
                          setExpandedCampaignId((prev) =>
                            prev === campaign.id ? null : campaign.id
                          )
                        }
                        accentBorder={isExpanded}
                        header={
                          <div className="flex flex-wrap items-center justify-between gap-3">
                            <div className="min-w-0 space-y-1">
                              <div className="flex flex-wrap items-center gap-2.5">
                                <h3 className="font-display text-base font-semibold text-[var(--color-ink)]">
                                  {campaign.name}
                                </h3>
                                <StatusBadge status={campaign.status} />
                              </div>
                              <div className="truncate text-xs text-[var(--color-muted)]">
                                {campaign.target.name}{" "}
                                {campaign.target.target_url}
                              </div>
                            </div>

                            <div className="flex items-center gap-4 text-right text-[11px] text-[var(--color-dim)]">
                              <div>
                                <div className="text-[10px] text-[var(--color-dim)]">
                                  Stage
                                </div>
                                <div className="mt-0.5 capitalize text-[var(--color-muted)]">
                                  {campaign.current_stage}
                                </div>
                              </div>
                              <div>
                                <div className="text-[10px] text-[var(--color-dim)]">
                                  Updated
                                </div>
                                <div className="mt-0.5 flex items-center gap-1 text-[var(--color-muted)]">
                                  <Clock3 className="h-3 w-3" />
                                  {new Date(
                                    campaign.updated_at
                                  ).toLocaleTimeString()}
                                </div>
                              </div>
                            </div>
                          </div>
                        }
                      >
                        <CampaignDetail
                          campaign={campaign}
                          refreshTick={refreshTick}
                          onActionComplete={loadDashboard}
                          onDelete={handleDeleteCampaign}
                        />
                      </ExpandableCard>
                      </motion.div>
                    );
                  })}
                </div>
              )}
            </section>
            <aside className="dashboard-sidebar" aria-label="Gateway telemetry">
              <GatewayObservabilityPanel observability={observability} />
            </aside>
            </div>
          </main>

          <footer className="mt-10 flex flex-wrap items-center justify-between gap-2 border-t border-[var(--color-rule)] pt-5 text-[10px] text-[var(--color-dim)]">
            <span>Kakarot</span>
            <span>AI agents plan. Deterministic engines execute.</span>
          </footer>
        </div>
      </RubberBandRefresh>
      </>
    </MotionConfig>
  );
}

export default App;
