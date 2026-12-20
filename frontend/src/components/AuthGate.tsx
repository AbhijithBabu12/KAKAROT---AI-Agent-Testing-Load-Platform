import { Loader2, RefreshCw } from "lucide-react";
import { useState } from "react";
import { supabase } from "../lib/supabase";

interface AuthGateProps {
  initialError?: string | null;
  onRetryAnonymous?: () => Promise<void> | void;
}

export function AuthGate({ initialError, onRetryAnonymous }: AuthGateProps) {
  const [oauthBusy, setOauthBusy] = useState(false);
  const [retryBusy, setRetryBusy] = useState(false);
  const [error, setError] = useState<string | null>(initialError ?? null);

  const handleGoogleSignIn = async () => {
    if (!supabase) return;
    setError(null);
    setOauthBusy(true);
    try {
      const { error: oauthErr } = await supabase.auth.signInWithOAuth({
        provider: "google",
        options: {
          redirectTo: window.location.origin,
        },
      });
      if (oauthErr) throw oauthErr;
    } catch (err) {
      setError(err instanceof Error ? err.message : "Google sign-in failed.");
      setOauthBusy(false);
    }
  };

  const handleRetry = async () => {
    if (!onRetryAnonymous) return;
    setError(null);
    setRetryBusy(true);
    try {
      await onRetryAnonymous();
    } finally {
      setRetryBusy(false);
    }
  };

  return (
    <div className="relative z-10 flex min-h-screen items-center justify-center px-4 py-12">
      <div className="w-full max-w-md overflow-hidden rounded-2xl border border-[var(--color-rule)] bg-[var(--color-paper-2)] p-6 shadow-2xl backdrop-blur-xl sm:p-7">
        <div className="flex flex-col gap-2.5 border-b border-[var(--color-rule)] pb-4">
          <img
            src="/kakarot-logo.png"
            alt="Kakarot"
            draggable={false}
            className="h-9 w-auto self-start select-none"
          />
          <p className="text-xs leading-relaxed text-[var(--color-muted)]">
            Autonomous AI testing &amp; deterministic load platform.
          </p>
        </div>

        <div className="mt-5 space-y-3">
          {error && (
            <div className="dashboard-alert dashboard-alert--error rounded-xl border px-3.5 py-2.5 text-xs leading-relaxed">
              {error}
            </div>
          )}

          {onRetryAnonymous && (
            <button
              type="button"
              disabled={retryBusy || oauthBusy}
              onClick={() => void handleRetry()}
              className="flex w-full cursor-pointer items-center justify-center gap-2 rounded-xl bg-[var(--color-accent)] px-4 py-2.5 text-sm font-semibold text-[var(--color-accent-ink)] transition hover:brightness-105 disabled:cursor-not-allowed disabled:opacity-50"
            >
              {retryBusy ? (
                <Loader2 className="h-4 w-4 animate-spin" />
              ) : (
                <RefreshCw className="h-4 w-4" />
              )}
              <span>Continue Without Login</span>
            </button>
          )}

          <button
            type="button"
            disabled={oauthBusy || retryBusy}
            onClick={() => void handleGoogleSignIn()}
            className="flex w-full cursor-pointer items-center justify-center gap-2.5 rounded-xl border border-[var(--color-rule)] bg-[var(--color-paper-3)] px-4 py-2.5 text-sm font-medium text-[var(--color-ink)] transition hover:border-[var(--color-accent)]/50 hover:bg-[var(--color-paper)] disabled:cursor-not-allowed disabled:opacity-50"
          >
            {oauthBusy ? (
              <Loader2 className="h-4 w-4 animate-spin text-[var(--color-accent)]" />
            ) : (
              <svg className="h-4 w-4 shrink-0" viewBox="0 0 24 24" aria-hidden="true">
                <path
                  fill="#EA4335"
                  d="M12 10.2v3.9h5.5c-.24 1.26-.96 2.33-2.04 3.04l3.3 2.56c1.92-1.77 3.03-4.38 3.03-7.48 0-.72-.06-1.41-.19-2.07H12z"
                />
                <path
                  fill="#4285F4"
                  d="M3.88 14.37l-.74 2.75-2.7.06A11.96 11.96 0 0 1 0 12c0-1.93.46-3.75 1.27-5.36l2.63.48 1.15 2.61A7.16 7.16 0 0 0 4.8 12c0 .83.14 1.63.39 2.37z"
                />
                <path
                  fill="#FBBC05"
                  d="M12 24c3.24 0 5.95-1.07 7.93-2.9l-3.3-2.56c-.91.61-2.08.98-3.63.98-2.79 0-5.16-1.88-6.01-4.42H1.14v2.65A12 12 0 0 0 12 24z"
                />
                <path
                  fill="#34A853"
                  d="M12 4.75c1.76 0 3.34.61 4.58 1.8l3.44-3.44C17.94 1.19 15.23 0 12 0 7.31 0 3.26 2.69 1.27 6.64l3.92 3.04C6.04 6.63 8.81 4.75 12 4.75z"
                />
              </svg>
            )}
            <span>Continue with Google</span>
          </button>
        </div>
      </div>
    </div>
  );
}
