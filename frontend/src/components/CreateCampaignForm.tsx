import { Plus, ShieldCheck, Trash2 } from "lucide-react";
import { useState } from "react";
import type { TargetConfig, TargetEnvironment } from "../types/kakarot";
import { MagicSurface } from "./effects/MagicSurface";
import { ExpandableCard } from "./motion/ExpandableCard";
import { PulseConfirmButton } from "./motion/PulseConfirmButton";

interface CreateCampaignFormProps {
  onCreate: (payload: { name: string; target: TargetConfig }) => Promise<void>;
}

const DEFAULT_FORM = {
  campaignName: "",
  appName: "",
  targetUrl: "http://127.0.0.1:8080",
  openapiUrl: "",
  environment: "staging" as TargetEnvironment,
  allowProduction: false,
  objective: "",
  allowedDomainsText: "",
  maxVirtualUsers: 5,
  maxRequestsPerSecond: 10,
  maxDurationSeconds: 30,
};

export function CreateCampaignForm({ onCreate }: CreateCampaignFormProps) {
  const [expanded, setExpanded] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [form, setForm] = useState(DEFAULT_FORM);
  const [credentials, setCredentials] = useState<
    Array<{ role: string; envRef: string }>
  >([{ role: "", envRef: "" }]);

  const validate = (): string | null => {
    if (form.campaignName.trim().length < 2) {
      return "Campaign name must be at least 2 characters.";
    }
    if (form.appName.trim().length < 2) {
      return "Application name must be at least 2 characters.";
    }
    if (!/^https?:\/\//i.test(form.targetUrl.trim())) {
      return "Target URL must start with http:// or https://.";
    }
    if (
      form.openapiUrl.trim() &&
      !/^https?:\/\//i.test(form.openapiUrl.trim())
    ) {
      return "OpenAPI URL must start with http:// or https://.";
    }
    if (form.objective.trim().length < 10) {
      return "Testing objective must be at least 10 characters.";
    }
    if (
      form.maxVirtualUsers < 1 ||
      form.maxVirtualUsers > 100 ||
      form.maxRequestsPerSecond < 1 ||
      form.maxRequestsPerSecond > 50 ||
      form.maxDurationSeconds < 1 ||
      form.maxDurationSeconds > 600
    ) {
      return "Safety limits must be within 1–100 VUs, 1–50 RPS and 1–600 seconds.";
    }
    if (form.environment === "production" && !form.allowProduction) {
      return "Production runs require explicit authorization below.";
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
      const allowedDomains = form.allowedDomainsText
        .split(",")
        .map((d) => d.trim())
        .filter(Boolean);

      const credentialRefs: Record<string, string> = {};
      for (const pair of credentials) {
        if (pair.role.trim() && pair.envRef.trim()) {
          credentialRefs[pair.role.trim()] = pair.envRef.trim();
        }
      }

      await onCreate({
        name: form.campaignName.trim(),
        target: {
          name: form.appName.trim(),
          target_url: form.targetUrl.trim(),
          openapi_url: form.openapiUrl.trim() || null,
          environment: form.environment,
          allow_production: form.allowProduction,
          objective: form.objective.trim(),
          allowed_domains: allowedDomains,
          credential_refs: credentialRefs,
          max_virtual_users: Number(form.maxVirtualUsers),
          max_requests_per_second: Number(form.maxRequestsPerSecond),
          max_duration_seconds: Number(form.maxDurationSeconds),
        },
      });
      setForm(DEFAULT_FORM);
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
              Configure target URL, allowed scope, credential references, and safety limits
            </p>
          </div>
        </div>
      }
    >
      <div
        className="space-y-5"
        onKeyDown={(event) => {
          if ((event.metaKey || event.ctrlKey) && event.key === "Enter") {
            event.preventDefault();
            void handleSubmit();
          }
        }}
      >
        <div className="grid gap-4 md:grid-cols-2">
          <label className="space-y-1.5">
            <span className="text-xs font-medium text-[var(--color-ink-2)]">Campaign Name</span>
            <input
              value={form.campaignName}
              onChange={(e) => setForm({ ...form, campaignName: e.target.value })}
              placeholder="e.g. Checkout flow load test"
              className="w-full rounded-xl border border-[var(--color-rule)] bg-[var(--color-paper-2)] px-3.5 py-2.5 text-sm text-[var(--color-ink)] placeholder-[var(--color-dim)] outline-none transition focus:border-[var(--color-accent)]"
            />
          </label>

          <label className="space-y-1.5">
            <span className="text-xs font-medium text-[var(--color-ink-2)]">Application Name</span>
            <input
              value={form.appName}
              onChange={(e) => setForm({ ...form, appName: e.target.value })}
              placeholder="e.g. Acme web application"
              className="w-full rounded-xl border border-[var(--color-rule)] bg-[var(--color-paper-2)] px-3.5 py-2.5 text-sm text-[var(--color-ink)] placeholder-[var(--color-dim)] outline-none transition focus:border-[var(--color-accent)]"
            />
          </label>

          <label className="space-y-1.5">
            <span className="text-xs font-medium text-[var(--color-ink-2)]">Target Base URL</span>
            <input
              value={form.targetUrl}
              onChange={(e) => setForm({ ...form, targetUrl: e.target.value })}
              placeholder="https://staging.example.com"
              className="w-full rounded-xl border border-[var(--color-rule)] bg-[var(--color-paper-2)] px-3.5 py-2.5 text-sm text-[var(--color-ink)] placeholder-[var(--color-dim)] outline-none transition focus:border-[var(--color-accent)]"
            />
          </label>

          <label className="space-y-1.5">
            <span className="text-xs font-medium text-[var(--color-ink-2)]">
              OpenAPI Spec URL{" "}
              <span className="text-[var(--color-dim)]">(optional)</span>
            </span>
            <input
              value={form.openapiUrl}
              onChange={(e) => setForm({ ...form, openapiUrl: e.target.value })}
              placeholder="https://staging.example.com/openapi.json"
              className="w-full rounded-xl border border-[var(--color-rule)] bg-[var(--color-paper-2)] px-3.5 py-2.5 text-sm text-[var(--color-ink)] placeholder-[var(--color-dim)] outline-none transition focus:border-[var(--color-accent)]"
            />
          </label>

          <label className="space-y-1.5 md:col-span-2">
            <span className="text-xs font-medium text-[var(--color-ink-2)]">
              Allowed Domains <span className="text-[var(--color-dim)]">(comma-separated, optional)</span>
            </span>
            <input
              value={form.allowedDomainsText}
              onChange={(e) => setForm({ ...form, allowedDomainsText: e.target.value })}
              placeholder="Defaults to target URL host"
              className="w-full rounded-xl border border-[var(--color-rule)] bg-[var(--color-paper-2)] px-3.5 py-2.5 text-sm text-[var(--color-ink)] placeholder-[var(--color-dim)] outline-none transition focus:border-[var(--color-accent)]"
            />
          </label>
        </div>

        <label className="block space-y-1.5">
          <span className="text-xs font-medium text-[var(--color-ink-2)]">Testing Objective</span>
          <textarea
            rows={2}
            maxLength={1000}
            value={form.objective}
            onChange={(e) => setForm({ ...form, objective: e.target.value })}
            placeholder="Describe workflows, edge cases, and concurrency behavior to verify..."
            className="w-full rounded-xl border border-[var(--color-rule)] bg-[var(--color-paper-2)] px-3.5 py-2.5 text-sm text-[var(--color-ink)] placeholder-[var(--color-dim)] outline-none transition focus:border-[var(--color-accent)]"
          />
          <div className="flex items-center justify-between text-[10px] text-[var(--color-dim)]">
            <span>
              {form.objective.trim().length > 0 &&
              form.objective.trim().length < 10
                ? "At least 10 characters required"
                : "Describe positive, negative, and concurrency coverage"}
            </span>
            <span>{form.objective.length}/1000</span>
          </div>
        </label>

        <div className="grid gap-4 md:grid-cols-4">
          <label className="space-y-1.5">
            <span className="text-xs font-medium text-[var(--color-ink-2)]">Environment</span>
            <select
              value={form.environment}
              onChange={(e) =>
                setForm({ ...form, environment: e.target.value as TargetEnvironment })
              }
              className="w-full rounded-xl border border-[var(--color-rule)] bg-[var(--color-paper-2)] px-3 py-2.5 text-sm text-[var(--color-ink)] outline-none transition focus:border-[var(--color-accent)]"
            >
              <option value="local">local</option>
              <option value="development">development</option>
              <option value="staging">staging</option>
              <option value="production">production</option>
            </select>
          </label>

          <label className="space-y-1.5">
            <span className="text-xs font-medium text-[var(--color-ink-2)]">Max Virtual Users</span>
            <input
              type="number"
              min={1}
              max={100}
              value={form.maxVirtualUsers}
              onChange={(e) => setForm({ ...form, maxVirtualUsers: Number(e.target.value) })}
              className="w-full rounded-xl border border-[var(--color-rule)] bg-[var(--color-paper-2)] px-3.5 py-2.5 text-sm text-[var(--color-ink)] outline-none transition focus:border-[var(--color-accent)]"
            />
          </label>

          <label className="space-y-1.5">
            <span className="text-xs font-medium text-[var(--color-ink-2)]">Max RPS</span>
            <input
              type="number"
              min={1}
              max={50}
              value={form.maxRequestsPerSecond}
              onChange={(e) =>
                setForm({ ...form, maxRequestsPerSecond: Number(e.target.value) })
              }
              className="w-full rounded-xl border border-[var(--color-rule)] bg-[var(--color-paper-2)] px-3.5 py-2.5 text-sm text-[var(--color-ink)] outline-none transition focus:border-[var(--color-accent)]"
            />
          </label>

          <label className="space-y-1.5">
            <span className="text-xs font-medium text-[var(--color-ink-2)]">Max Duration (s)</span>
            <input
              type="number"
              min={1}
              max={600}
              value={form.maxDurationSeconds}
              onChange={(e) =>
                setForm({ ...form, maxDurationSeconds: Number(e.target.value) })
              }
              className="w-full rounded-xl border border-[var(--color-rule)] bg-[var(--color-paper-2)] px-3.5 py-2.5 text-sm text-[var(--color-ink)] outline-none transition focus:border-[var(--color-accent)]"
            />
          </label>
        </div>

        {/* Credential refs */}
        <MagicSurface radius={12} spotlightRadius={150}>
          <div className="space-y-2 rounded-xl border border-[var(--color-rule)] bg-[var(--color-paper-2)] p-3.5">
          <div className="flex items-center justify-between">
            <span className="text-xs font-medium text-[var(--color-ink-2)]">
              Credential References <span className="text-[var(--color-dim)]">(env var names, never raw passwords)</span>
            </span>
            <button
              type="button"
              onClick={() =>
                setCredentials((prev) => [...prev, { role: "", envRef: "" }])
              }
              className="cursor-pointer text-xs font-medium text-[var(--color-accent)] hover:text-[var(--color-accent)]"
            >
              + Add role
            </button>
          </div>
          <div className="space-y-2">
            {credentials.map((cred, idx) => (
              <div key={idx} className="flex items-center gap-2">
                <input
                  value={cred.role}
                  onChange={(e) =>
                    setCredentials((prev) =>
                      prev.map((item, i) =>
                        i === idx ? { ...item, role: e.target.value } : item
                      )
                    )
                  }
                  placeholder="Role (e.g. user_1)"
                  className="w-1/3 rounded-lg border border-[var(--color-rule)] bg-[var(--color-paper)] px-3 py-1.5 text-xs text-[var(--color-ink)] outline-none focus:border-[var(--color-accent)]"
                />
                <input
                  value={cred.envRef}
                  onChange={(e) =>
                    setCredentials((prev) =>
                      prev.map((item, i) =>
                        i === idx ? { ...item, envRef: e.target.value } : item
                      )
                    )
                  }
                  placeholder="env:VAR_NAME"
                  className="flex-1 rounded-lg border border-[var(--color-rule)] bg-[var(--color-paper)] px-3 py-1.5 text-xs text-[var(--color-ink)] outline-none focus:border-[var(--color-accent)]"
                />
                <button
                  type="button"
                  onClick={() =>
                    setCredentials((prev) => prev.filter((_, i) => i !== idx))
                  }
                  className="cursor-pointer rounded-lg p-1.5 text-[var(--color-dim)] hover:text-[var(--color-accent)]"
                >
                  <Trash2 className="h-3.5 w-3.5" />
                </button>
              </div>
            ))}
          </div>
          </div>
        </MagicSurface>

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
            ⌘/Ctrl + Enter to launch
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
