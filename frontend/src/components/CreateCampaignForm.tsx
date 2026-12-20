import {
  ChevronDown,
  FileJson,
  Gauge,
  HelpCircle,
  KeyRound,
  Plus,
  ShieldCheck,
  Sparkles,
  Trash2,
} from "lucide-react";
import { useState } from "react";
import type {
  LoadProfile,
  TargetConfig,
  TargetEnvironment,
  TestAccountInput,
} from "../types/kakarot";
import { ExpandableCard } from "./motion/ExpandableCard";
import { PulseConfirmButton } from "./motion/PulseConfirmButton";

interface CreateCampaignFormProps {
  onCreate: (payload: {
    name: string;
    target: TargetConfig;
    test_accounts?: TestAccountInput[];
  }) => Promise<void>;
}

interface AccountRow {
  role: string;
  mode: "direct" | "env";
  username: string;
  password: string;
  envRef: string;
}

const LOAD_PRESETS = [
  {
    id: "smoke",
    label: "Quick Smoke",
    subtitle: "5 users · 15s",
    vus: 5,
    rps: 10,
    duration: 15,
  },
  {
    id: "capacity",
    label: "Capacity Probe",
    subtitle: "25 users · 30s",
    vus: 25,
    rps: 40,
    duration: 30,
  },
  {
    id: "stress",
    label: "Heavy Stress",
    subtitle: "60 users · 45s",
    vus: 60,
    rps: 80,
    duration: 45,
  },
] as const;

const OBJECTIVE_PRESETS = [
  {
    label: "Full Functional & Capacity",
    text: "Explore all main pages and forms, test positive and invalid inputs, verify sign-in if present, and find how many concurrent users the app can handle smoothly.",
  },
  {
    label: "IPL Auction Concurrency",
    text: "Explore login and auction rooms, test valid and invalid bids, simulate concurrent bidders, and measure response latency under load.",
  },
  {
    label: "Auth & Form Safety",
    text: "Test sign-in, session persistence, dropdown and form submissions, and validate error handling on invalid inputs.",
  },
] as const;

const INITIAL_FORM = {
  campaignName: "",
  appName: "",
  targetUrl: "",
  openapiUrl: "",
  environment: "staging" as TargetEnvironment,
  allowProduction: false,
  objective: "",
  allowedDomainsText: "",
  loadProfile: "step_ramp" as LoadProfile,
  maxVirtualUsers: 25,
  maxRequestsPerSecond: 40,
  maxDurationSeconds: 30,
};

export function CreateCampaignForm({ onCreate }: CreateCampaignFormProps) {
  const [expanded, setExpanded] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [form, setForm] = useState(INITIAL_FORM);
  const [selectedPreset, setSelectedPreset] = useState<string>("capacity");
  const [requiresLogin, setRequiresLogin] = useState(false);
  const [showAdvanced, setShowAdvanced] = useState(false);
  const [postmanCollection, setPostmanCollection] = useState<Record<
    string,
    unknown
  > | null>(null);
  const [postmanFileName, setPostmanFileName] = useState<string | null>(null);

  const [accounts, setAccounts] = useState<AccountRow[]>([
    {
      role: "standard_user",
      mode: "direct",
      username: "",
      password: "",
      envRef: "",
    },
  ]);

  const applyLoadPreset = (presetId: string) => {
    setSelectedPreset(presetId);
    const preset = LOAD_PRESETS.find((p) => p.id === presetId);
    if (preset) {
      setForm((prev) => ({
        ...prev,
        maxVirtualUsers: preset.vus,
        maxRequestsPerSecond: preset.rps,
        maxDurationSeconds: preset.duration,
      }));
    }
  };

  const handlePostmanUpload = async (
    event: React.ChangeEvent<HTMLInputElement>
  ) => {
    const file = event.target.files?.[0];
    if (!file) return;
    try {
      const text = await file.text();
      const parsed = JSON.parse(text) as Record<string, unknown>;
      if (!parsed || typeof parsed !== "object" || !Array.isArray(parsed.item)) {
        setError("Selected file does not look like a Postman v2.0/v2.1 collection.");
        return;
      }
      setError(null);
      setPostmanCollection(parsed);
      setPostmanFileName(file.name);
    } catch {
      setError("Could not parse Postman collection JSON.");
    }
  };

  const deriveHostName = (url: string): string => {
    try {
      return new URL(url).hostname || "Target App";
    } catch {
      return "Target App";
    }
  };

  const validate = (): string | null => {
    if (!/^https?:\/\//i.test(form.targetUrl.trim())) {
      return "Enter a valid Website URL starting with http:// or https://.";
    }
    const resolvedAppName =
      form.appName.trim() || deriveHostName(form.targetUrl.trim());
    if (resolvedAppName.length < 2) {
      return "Application name must be at least 2 characters.";
    }
    if (
      form.openapiUrl.trim() &&
      !/^https?:\/\//i.test(form.openapiUrl.trim())
    ) {
      return "OpenAPI URL must start with http:// or https://.";
    }
    if (form.objective.trim().length < 10) {
      return "Tell Kakarot what to test (at least 10 characters, or pick a quick preset).";
    }
    if (
      form.maxVirtualUsers < 1 ||
      form.maxVirtualUsers > 500 ||
      form.maxRequestsPerSecond < 1 ||
      form.maxRequestsPerSecond > 200 ||
      form.maxDurationSeconds < 1 ||
      form.maxDurationSeconds > 600
    ) {
      return "Safety limits must be within 1–500 VUs, 1–200 RPS, and 1–600 seconds.";
    }
    if (form.environment === "production" && !form.allowProduction) {
      return "Production runs require explicit authorization below.";
    }
    if (requiresLogin) {
      const hasAnyCred = accounts.some((a) =>
        a.mode === "direct"
          ? a.role.trim() && (a.username.trim() || a.password)
          : a.role.trim() && a.envRef.trim()
      );
      if (!hasAnyCred) {
        return "Add at least one sign-in account (or turn off 'Requires sign-in').";
      }
    }
    return null;
  };

  const handleSubmit = async () => {
    const validationError = validate();
    if (validationError) {
      setError(validationError);
      return;
    }
    setError(null);
    setSubmitting(true);
    try {
      const cleanUrl = form.targetUrl.trim();
      const resolvedAppName = form.appName.trim() || deriveHostName(cleanUrl);
      const resolvedCampaignName =
        form.campaignName.trim() || `${resolvedAppName} Test`;

      const allowedDomains = form.allowedDomainsText
        .split(",")
        .map((d) => d.trim())
        .filter(Boolean);

      const credentialRefs: Record<string, string> = {};
      const testAccounts: TestAccountInput[] = [];

      if (requiresLogin) {
        for (const row of accounts) {
          const role = row.role.trim();
          if (!role) continue;
          if (row.mode === "env" && row.envRef.trim()) {
            credentialRefs[role] = row.envRef.trim();
          } else if (
            row.mode === "direct" &&
            (row.username.trim() || row.password)
          ) {
            testAccounts.push({
              role,
              username: row.username.trim() || null,
              password: row.password || null,
            });
          }
        }
      }

      await onCreate({
        name: resolvedCampaignName,
        target: {
          name: resolvedAppName,
          target_url: cleanUrl,
          openapi_url: form.openapiUrl.trim() || null,
          postman_collection: postmanCollection,
          environment: form.environment,
          allow_production: form.allowProduction,
          objective: form.objective.trim(),
          allowed_domains: allowedDomains,
          credential_refs: credentialRefs,
          load_profile: form.loadProfile,
          max_virtual_users: Number(form.maxVirtualUsers),
          max_requests_per_second: Number(form.maxRequestsPerSecond),
          max_duration_seconds: Number(form.maxDurationSeconds),
        },
        test_accounts: testAccounts,
      });

      setForm(INITIAL_FORM);
      setRequiresLogin(false);
      setPostmanCollection(null);
      setPostmanFileName(null);
      setExpanded(false);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to create campaign");
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <ExpandableCard
      expanded={expanded}
      onToggle={() => setExpanded((prev) => !prev)}
      accentBorder={expanded}
      header={
        <div className="flex items-center gap-3">
          <span className="flex h-10 w-10 items-center justify-center rounded-xl border border-[var(--color-accent)]/40 bg-[var(--color-accent)]/15 text-[var(--color-accent)]">
            <Plus className="h-5 w-5" />
          </span>
          <div>
            <h2 className="font-display text-base font-semibold text-[var(--color-ink)]">
              Launch New Testing Campaign
            </h2>
            <p className="text-xs text-[var(--color-muted)]">
              3 simple steps: Website URL, capacity goal, and optional login account
            </p>
          </div>
        </div>
      }
    >
      <div
        className="space-y-4"
        onKeyDown={(event) => {
          if ((event.metaKey || event.ctrlKey) && event.key === "Enter") {
            event.preventDefault();
            void handleSubmit();
          }
        }}
      >
        {/* Step 1: Target & Goal */}
        <div className="space-y-3">
          <div className="flex items-center gap-2 text-xs font-semibold text-[var(--color-ink-2)]">
            <span className="flex h-5 w-5 items-center justify-center rounded-full bg-[var(--color-accent)]/15 text-[11px] text-[var(--color-accent)]">
              1
            </span>
            Which website should Kakarot test?
          </div>

          <div className="grid gap-3 md:grid-cols-2">
            <label className="space-y-1.5 md:col-span-2">
              <span className="text-xs font-medium text-[var(--color-ink-2)]">
                Website URL <span className="text-[var(--color-accent)]">*</span>
              </span>
              <input
                value={form.targetUrl}
                onChange={(e) => setForm({ ...form, targetUrl: e.target.value })}
                placeholder="e.g. https://your-staging-app.netlify.app"
                className="w-full rounded-xl border border-[var(--color-rule)] bg-[var(--color-paper-2)] px-3.5 py-2.5 text-sm text-[var(--color-ink)] placeholder-[var(--color-dim)] outline-none transition focus:border-[var(--color-accent)]"
              />
            </label>

            <label className="space-y-1.5">
              <span className="text-xs font-medium text-[var(--color-ink-2)]">
                App Name{" "}
                <span className="text-[var(--color-dim)]">(optional)</span>
              </span>
              <input
                value={form.appName}
                onChange={(e) => setForm({ ...form, appName: e.target.value })}
                placeholder="e.g. IPL Auction Staging"
                className="w-full rounded-xl border border-[var(--color-rule)] bg-[var(--color-paper-2)] px-3.5 py-2.5 text-sm text-[var(--color-ink)] placeholder-[var(--color-dim)] outline-none transition focus:border-[var(--color-accent)]"
              />
            </label>

            <label className="space-y-1.5">
              <span className="text-xs font-medium text-[var(--color-ink-2)]">
                Test Run Name{" "}
                <span className="text-[var(--color-dim)]">(optional)</span>
              </span>
              <input
                value={form.campaignName}
                onChange={(e) =>
                  setForm({ ...form, campaignName: e.target.value })
                }
                placeholder="e.g. Pre-release load check"
                className="w-full rounded-xl border border-[var(--color-rule)] bg-[var(--color-paper-2)] px-3.5 py-2.5 text-sm text-[var(--color-ink)] placeholder-[var(--color-dim)] outline-none transition focus:border-[var(--color-accent)]"
              />
            </label>
          </div>

          <div className="space-y-1.5">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <span className="text-xs font-medium text-[var(--color-ink-2)]">
                What do you want to find out?{" "}
                <span className="text-[var(--color-accent)]">*</span>
              </span>
              <div className="flex flex-wrap gap-1.5">
                {OBJECTIVE_PRESETS.map((preset) => (
                  <button
                    key={preset.label}
                    type="button"
                    onClick={() => setForm({ ...form, objective: preset.text })}
                    className="inline-flex cursor-pointer items-center gap-1 rounded-full border border-[var(--color-rule)] bg-[var(--color-paper-2)] px-2.5 py-1 text-[10px] text-[var(--color-ink-2)] hover:border-[var(--color-accent)]/50 hover:text-[var(--color-accent)]"
                  >
                    <Sparkles className="h-2.5 w-2.5 text-[var(--color-accent)]" />
                    {preset.label}
                  </button>
                ))}
              </div>
            </div>
            <textarea
              rows={2}
              maxLength={1000}
              value={form.objective}
              onChange={(e) => setForm({ ...form, objective: e.target.value })}
              placeholder="e.g. Test login, core forms, and find how many simultaneous users the site handles smoothly."
              className="w-full rounded-xl border border-[var(--color-rule)] bg-[var(--color-paper-2)] px-3.5 py-2.5 text-sm text-[var(--color-ink)] placeholder-[var(--color-dim)] outline-none transition focus:border-[var(--color-accent)]"
            />
          </div>
        </div>

        {/* Step 2: Load & Capacity Goal */}
        <div className="space-y-3 border-t border-[var(--color-rule)] pt-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-2 text-xs font-semibold text-[var(--color-ink-2)]">
              <span className="flex h-5 w-5 items-center justify-center rounded-full bg-[var(--color-accent)]/15 text-[11px] text-[var(--color-accent)]">
                2
              </span>
              How hard should we test concurrency?
            </div>

            <label className="inline-flex cursor-pointer select-none items-center gap-2 rounded-lg border border-[var(--color-rule)] bg-[var(--color-paper)] px-2.5 py-1.5 text-[11px] text-[var(--color-ink-2)] transition hover:border-[var(--color-accent)]/40">
              <input
                type="checkbox"
                checked={form.loadProfile === "step_ramp"}
                onChange={(e) =>
                  setForm({
                    ...form,
                    loadProfile: e.target.checked ? "step_ramp" : "steady",
                  })
                }
                className="h-4 w-4 shrink-0 cursor-pointer rounded accent-[var(--color-accent)]"
              />
              <Gauge className="h-3.5 w-3.5 shrink-0 text-[var(--color-accent)]" />
              <span>Step-ramp to find capacity limit</span>
            </label>
          </div>

          <div className="grid grid-cols-2 gap-2 sm:grid-cols-4">
            {LOAD_PRESETS.map((preset) => {
              const active = selectedPreset === preset.id;
              return (
                <button
                  key={preset.id}
                  type="button"
                  onClick={() => applyLoadPreset(preset.id)}
                  className={`cursor-pointer rounded-xl border px-3 py-2 text-left transition ${
                    active
                      ? "border-[var(--color-accent)] bg-[var(--color-accent)]/12 text-[var(--color-ink)]"
                      : "border-[var(--color-rule)] bg-[var(--color-paper-2)] text-[var(--color-muted)] hover:text-[var(--color-ink)]"
                  }`}
                >
                  <div className="text-xs font-medium">{preset.label}</div>
                  <div className="mt-0.5 text-[10px] opacity-80">
                    {preset.subtitle}
                  </div>
                </button>
              );
            })}

            <button
              type="button"
              onClick={() => {
                setSelectedPreset("custom");
                setShowAdvanced(true);
              }}
              className={`cursor-pointer rounded-xl border px-3 py-2 text-left transition ${
                selectedPreset === "custom"
                  ? "border-[var(--color-accent)] bg-[var(--color-accent)]/12 text-[var(--color-ink)]"
                  : "border-[var(--color-rule)] bg-[var(--color-paper-2)] text-[var(--color-muted)] hover:text-[var(--color-ink)]"
              }`}
            >
              <div className="text-xs font-medium">Custom Limits</div>
              <div className="mt-0.5 text-[10px] opacity-80">
                {form.maxVirtualUsers} VUs · {form.maxRequestsPerSecond} RPS
              </div>
            </button>
          </div>
        </div>

        {/* Step 3: Optional Sign-In Account */}
        <div className="space-y-3 rounded-xl border border-[var(--color-rule)] bg-[var(--color-paper-2)] p-3.5">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <label className="inline-flex cursor-pointer select-none items-center gap-2.5 text-xs font-medium text-[var(--color-ink-2)]">
              <input
                type="checkbox"
                checked={requiresLogin}
                onChange={(e) => setRequiresLogin(e.target.checked)}
                className="h-4 w-4 shrink-0 cursor-pointer rounded accent-[var(--color-accent)]"
              />
              <KeyRound className="h-3.5 w-3.5 shrink-0 text-[var(--color-accent)]" />
              <span>This website requires login / sign-in</span>
            </label>

              {requiresLogin && (
                <button
                  type="button"
                  onClick={() =>
                    setAccounts((prev) => [
                      ...prev,
                      {
                        role: `user_${prev.length + 1}`,
                        mode: "direct",
                        username: "",
                        password: "",
                        envRef: "",
                      },
                    ])
                  }
                  className="cursor-pointer text-xs font-medium text-[var(--color-accent)]"
                >
                  + Add another account
                </button>
              )}
            </div>

            {requiresLogin ? (
              <div className="space-y-3">
                <p className="flex items-start gap-1.5 text-[11px] text-[var(--color-dim)]">
                  <HelpCircle className="mt-0.5 h-3.5 w-3.5 shrink-0 text-[var(--color-accent)]" />
                  <span>
                    <strong className="text-[var(--color-ink-2)]">Role</strong>{" "}
                    labels the account type (e.g.{" "}
                    <code>customer</code>, <code>bidder</code>,{" "}
                    <code>admin</code>) so Kakarot assigns matching flows and
                    gives each account its own browser login session. Credentials
                    are stored privately for execution and never shown in reports.
                  </span>
                </p>

                {accounts.map((acc, idx) => (
                  <div
                    key={idx}
                    className="space-y-2 rounded-lg border border-[var(--color-rule)] bg-[var(--color-paper)] p-3"
                  >
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <input
                        value={acc.role}
                        onChange={(e) =>
                          setAccounts((prev) =>
                            prev.map((item, i) =>
                              i === idx
                                ? { ...item, role: e.target.value }
                                : item
                            )
                          )
                        }
                        placeholder="Role (e.g. customer, bidder, admin)"
                        className="w-full rounded-lg border border-[var(--color-rule)] bg-[var(--color-paper-2)] px-2.5 py-1.5 text-xs text-[var(--color-ink)] outline-none sm:w-56"
                      />

                      <div className="flex items-center gap-2">
                        <button
                          type="button"
                          onClick={() =>
                            setAccounts((prev) =>
                              prev.map((item, i) =>
                                i === idx
                                  ? {
                                      ...item,
                                      mode:
                                        item.mode === "direct"
                                          ? "env"
                                          : "direct",
                                    }
                                  : item
                              )
                            )
                          }
                          className="cursor-pointer text-[11px] text-[var(--color-muted)] underline hover:text-[var(--color-accent)]"
                        >
                          {acc.mode === "direct"
                            ? "Use env var instead"
                            : "Enter username/password"}
                        </button>

                        {accounts.length > 1 && (
                          <button
                            type="button"
                            onClick={() =>
                              setAccounts((prev) =>
                                prev.filter((_, i) => i !== idx)
                              )
                            }
                            className="cursor-pointer rounded-lg p-1 text-[var(--color-dim)] hover:text-[var(--color-accent)]"
                          >
                            <Trash2 className="h-3.5 w-3.5" />
                          </button>
                        )}
                      </div>
                    </div>

                    {acc.mode === "direct" ? (
                      <div className="grid gap-2 sm:grid-cols-2">
                        <input
                          value={acc.username}
                          onChange={(e) =>
                            setAccounts((prev) =>
                              prev.map((item, i) =>
                                i === idx
                                  ? { ...item, username: e.target.value }
                                  : item
                              )
                            )
                          }
                          placeholder="Username or email"
                          className="rounded-lg border border-[var(--color-rule)] bg-[var(--color-paper-2)] px-3 py-1.5 text-xs text-[var(--color-ink)] outline-none"
                        />
                        <input
                          type="password"
                          value={acc.password}
                          onChange={(e) =>
                            setAccounts((prev) =>
                              prev.map((item, i) =>
                                i === idx
                                  ? { ...item, password: e.target.value }
                                  : item
                              )
                            )
                          }
                          placeholder="Test account password"
                          className="rounded-lg border border-[var(--color-rule)] bg-[var(--color-paper-2)] px-3 py-1.5 text-xs text-[var(--color-ink)] outline-none"
                        />
                      </div>
                    ) : (
                      <input
                        value={acc.envRef}
                        onChange={(e) =>
                          setAccounts((prev) =>
                            prev.map((item, i) =>
                              i === idx
                                ? { ...item, envRef: e.target.value }
                                : item
                            )
                          )
                        }
                        placeholder="env:TEST_ACCOUNT_CREDS (in backend/.env)"
                        className="w-full rounded-lg border border-[var(--color-rule)] bg-[var(--color-paper-2)] px-3 py-1.5 text-xs text-[var(--color-ink)] outline-none"
                      />
                    )}
                  </div>
                ))}
              </div>
            ) : (
              <p className="text-[11px] text-[var(--color-dim)]">
                Turn this on if pages or actions require signing in with a test account.
              </p>
            )}
          </div>

        {/* Collapsed Advanced Settings (OpenAPI, Postman, Domains, Limits) */}
        <div className="rounded-xl border border-[var(--color-rule)] bg-[var(--color-paper-2)]/60">
          <button
            type="button"
            onClick={() => setShowAdvanced((prev) => !prev)}
            className="flex w-full cursor-pointer items-center justify-between px-4 py-2.5 text-xs font-medium text-[var(--color-ink-2)]"
          >
            <span>Advanced Options, Postman &amp; OpenAPI Import</span>
            <ChevronDown
              className={`h-4 w-4 transition-transform ${
                showAdvanced ? "rotate-180" : ""
              }`}
            />
          </button>

          {showAdvanced && (
            <div className="space-y-4 border-t border-[var(--color-rule)] p-4">
              <div className="grid gap-3 md:grid-cols-2">
                <label className="space-y-1.5">
                  <span className="text-xs font-medium text-[var(--color-ink-2)]">
                    OpenAPI Spec URL{" "}
                    <span className="text-[var(--color-dim)]">(optional)</span>
                  </span>
                  <input
                    value={form.openapiUrl}
                    onChange={(e) =>
                      setForm({ ...form, openapiUrl: e.target.value })
                    }
                    placeholder="https://staging.example.com/openapi.json"
                    className="w-full rounded-xl border border-[var(--color-rule)] bg-[var(--color-paper)] px-3 py-2 text-xs text-[var(--color-ink)] outline-none"
                  />
                </label>

                <div className="space-y-1.5">
                  <span className="text-xs font-medium text-[var(--color-ink-2)]">
                    Postman Collection JSON{" "}
                    <span className="text-[var(--color-dim)]">(optional)</span>
                  </span>
                  <label className="flex cursor-pointer items-center gap-2 rounded-xl border border-dashed border-[var(--color-rule)] bg-[var(--color-paper)] px-3 py-2 text-xs text-[var(--color-muted)] hover:border-[var(--color-accent)]">
                    <FileJson className="h-4 w-4 text-[var(--color-accent)]" />
                    <span className="truncate">
                      {postmanFileName
                        ? `Loaded: ${postmanFileName}`
                        : "Upload Postman v2.1 .json"}
                    </span>
                    <input
                      type="file"
                      accept=".json,application/json"
                      onChange={handlePostmanUpload}
                      className="hidden"
                    />
                  </label>
                </div>

                <label className="space-y-1.5 md:col-span-2">
                  <span className="text-xs font-medium text-[var(--color-ink-2)]">
                    Allowed Domains{" "}
                    <span className="text-[var(--color-dim)]">
                      (comma-separated, defaults to target host)
                    </span>
                  </span>
                  <input
                    value={form.allowedDomainsText}
                    onChange={(e) =>
                      setForm({ ...form, allowedDomainsText: e.target.value })
                    }
                    placeholder="e.g. staging.example.com, api.example.com"
                    className="w-full rounded-xl border border-[var(--color-rule)] bg-[var(--color-paper)] px-3 py-2 text-xs text-[var(--color-ink)] outline-none"
                  />
                </label>
              </div>

              <div className="grid gap-3 md:grid-cols-4">
                <label className="space-y-1">
                  <span className="text-xs text-[var(--color-ink-2)]">
                    Environment
                  </span>
                  <select
                    value={form.environment}
                    onChange={(e) =>
                      setForm({
                        ...form,
                        environment: e.target.value as TargetEnvironment,
                      })
                    }
                    className="w-full rounded-xl border border-[var(--color-rule)] bg-[var(--color-paper)] px-3 py-2 text-xs text-[var(--color-ink)] outline-none"
                  >
                    <option value="local">local</option>
                    <option value="development">development</option>
                    <option value="staging">staging</option>
                    <option value="production">production</option>
                  </select>
                </label>

                <label className="space-y-1">
                  <span className="text-xs text-[var(--color-ink-2)]">
                    Max Users (1–500)
                  </span>
                  <input
                    type="number"
                    min={1}
                    max={500}
                    value={form.maxVirtualUsers}
                    onChange={(e) => {
                      setSelectedPreset("custom");
                      setForm({
                        ...form,
                        maxVirtualUsers: Number(e.target.value),
                      });
                    }}
                    className="w-full rounded-xl border border-[var(--color-rule)] bg-[var(--color-paper)] px-3 py-2 text-xs text-[var(--color-ink)] outline-none"
                  />
                </label>

                <label className="space-y-1">
                  <span className="text-xs text-[var(--color-ink-2)]">
                    Max RPS (1–200)
                  </span>
                  <input
                    type="number"
                    min={1}
                    max={200}
                    value={form.maxRequestsPerSecond}
                    onChange={(e) => {
                      setSelectedPreset("custom");
                      setForm({
                        ...form,
                        maxRequestsPerSecond: Number(e.target.value),
                      });
                    }}
                    className="w-full rounded-xl border border-[var(--color-rule)] bg-[var(--color-paper)] px-3 py-2 text-xs text-[var(--color-ink)] outline-none"
                  />
                </label>

                <label className="space-y-1">
                  <span className="text-xs text-[var(--color-ink-2)]">
                    Duration (1–600s)
                  </span>
                  <input
                    type="number"
                    min={1}
                    max={600}
                    value={form.maxDurationSeconds}
                    onChange={(e) => {
                      setSelectedPreset("custom");
                      setForm({
                        ...form,
                        maxDurationSeconds: Number(e.target.value),
                      });
                    }}
                    className="w-full rounded-xl border border-[var(--color-rule)] bg-[var(--color-paper)] px-3 py-2 text-xs text-[var(--color-ink)] outline-none"
                  />
                </label>
              </div>
            </div>
          )}
        </div>

        {form.environment === "production" && (
          <label className="dashboard-alert dashboard-alert--warning flex cursor-pointer items-center gap-2.5 rounded-xl border px-3.5 py-2.5 text-xs">
            <input
              type="checkbox"
              checked={form.allowProduction}
              onChange={(e) =>
                setForm({ ...form, allowProduction: e.target.checked })
              }
              className="accent-[var(--color-accent)]"
            />
            <ShieldCheck className="h-4 w-4 shrink-0" />
            <span>
              I explicitly authorize running bounded testing against this production target.
            </span>
          </label>
        )}

        {error && (
          <div className="dashboard-alert dashboard-alert--error rounded-xl border px-3.5 py-2.5 text-xs">
            {error}
          </div>
        )}

        <div className="flex flex-wrap items-center justify-end gap-3">
          <span className="text-[10px] text-[var(--color-dim)]">
            ⌘/Ctrl + Enter to create
          </span>
          <PulseConfirmButton
            label="Create Campaign"
            icon={<Plus className="h-4 w-4" />}
            loading={submitting}
            onConfirm={handleSubmit}
          />
        </div>
      </div>
    </ExpandableCard>
  );
}
