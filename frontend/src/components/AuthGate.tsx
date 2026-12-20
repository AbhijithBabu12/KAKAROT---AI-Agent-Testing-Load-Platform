import { CheckCircle2, KeyRound, Loader2, LogIn, Mail, UserPlus } from "lucide-react";
import { useState } from "react";
import { supabase } from "../lib/supabase";

export function AuthGate() {
  const [mode, setMode] = useState<"signin" | "signup">("signin");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [busy, setBusy] = useState(false);
  const [oauthBusy, setOauthBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  const handleEmailAuth = async (event: React.FormEvent) => {
    event.preventDefault();
    if (!supabase) return;
    setError(null);
    setNotice(null);
    setBusy(true);

    try {
      if (mode === "signin") {
        const { error: signInErr } = await supabase.auth.signInWithPassword({
          email: email.trim(),
          password,
        });
        if (signInErr) throw signInErr;
      } else {
        const { data, error: signUpErr } = await supabase.auth.signUp({
          email: email.trim(),
          password,
          options: {
            emailRedirectTo: window.location.origin,
          },
        });
        if (signUpErr) throw signUpErr;
        if (!data.session) {
          setNotice(
            "Account created. Check your email inbox for the confirmation link, then sign in."
          );
          setMode("signin");
        }
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : "Authentication failed.");
    } finally {
      setBusy(false);
    }
  };

  const handleGoogleSignIn = async () => {
    if (!supabase) return;
    setError(null);
    setNotice(null);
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

  return (
    <div className="relative z-10 flex min-h-screen items-center justify-center px-4 py-12">
      <div className="w-full max-w-md rounded-2xl border border-[var(--color-rule)] bg-[var(--color-paper-2)] p-6 shadow-2xl backdrop-blur-xl sm:p-7">
        <div className="flex items-center gap-3 border-b border-[var(--color-rule)] pb-4">
          <img
            src="/kakarot-logo.png"
            alt="Kakarot"
            draggable={false}
            className="h-9 w-auto select-none"
          />
          <span className="h-7 w-px bg-[var(--color-rule)]" />
          <p className="text-xs leading-snug text-[var(--color-muted)]">
            Sign in to run autonomous tests and load campaigns
          </p>
        </div>

        <div className="mt-5 space-y-4">
          <button
            type="button"
            disabled={oauthBusy || busy}
            onClick={() => void handleGoogleSignIn()}
            className="flex w-full cursor-pointer items-center justify-center gap-2.5 rounded-xl border border-[var(--color-rule)] bg-[var(--color-paper-3)] px-4 py-2.5 text-sm font-medium text-[var(--color-ink)] transition hover:border-[var(--color-accent)]/50 hover:bg-[var(--color-paper)] disabled:cursor-not-allowed disabled:opacity-50"
          >
            {oauthBusy ? (
              <Loader2 className="h-4 w-4 animate-spin text-[var(--color-accent)]" />
            ) : (
              <svg className="h-4 w-4" viewBox="0 0 24 24" aria-hidden="true">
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

          <div className="flex items-center gap-3 text-[11px] text-[var(--color-dim)]">
            <span className="h-px flex-1 bg-[var(--color-rule)]" />
            <span>or with email</span>
            <span className="h-px flex-1 bg-[var(--color-rule)]" />
          </div>

          <div className="grid grid-cols-2 gap-1.5 rounded-xl border border-[var(--color-rule)] bg-[var(--color-paper)] p-1">
            <button
              type="button"
              onClick={() => {
                setMode("signin");
                setError(null);
              }}
              className={`cursor-pointer rounded-lg py-1.5 text-xs font-medium transition ${
                mode === "signin"
                  ? "bg-[var(--color-accent)] text-[var(--color-accent-ink)]"
                  : "text-[var(--color-muted)] hover:text-[var(--color-ink)]"
              }`}
            >
              Sign In
            </button>
            <button
              type="button"
              onClick={() => {
                setMode("signup");
                setError(null);
              }}
              className={`cursor-pointer rounded-lg py-1.5 text-xs font-medium transition ${
                mode === "signup"
                  ? "bg-[var(--color-accent)] text-[var(--color-accent-ink)]"
                  : "text-[var(--color-muted)] hover:text-[var(--color-ink)]"
              }`}
            >
              Create Account
            </button>
          </div>

          <form onSubmit={(e) => void handleEmailAuth(e)} className="space-y-3">
            <label className="block space-y-1">
              <span className="flex items-center gap-1.5 text-xs text-[var(--color-ink-2)]">
                <Mail className="h-3.5 w-3.5 text-[var(--color-accent)]" />
                Email
              </span>
              <input
                type="email"
                required
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                placeholder="you@example.com"
                className="w-full rounded-xl border border-[var(--color-rule)] bg-[var(--color-paper)] px-3.5 py-2.5 text-sm text-[var(--color-ink)] placeholder-[var(--color-dim)] outline-none focus:border-[var(--color-accent)]"
              />
            </label>

            <label className="block space-y-1">
              <span className="flex items-center gap-1.5 text-xs text-[var(--color-ink-2)]">
                <KeyRound className="h-3.5 w-3.5 text-[var(--color-accent)]" />
                Password
              </span>
              <input
                type="password"
                required
                minLength={6}
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                placeholder={
                  mode === "signup" ? "At least 6 characters" : "Your password"
                }
                className="w-full rounded-xl border border-[var(--color-rule)] bg-[var(--color-paper)] px-3.5 py-2.5 text-sm text-[var(--color-ink)] placeholder-[var(--color-dim)] outline-none focus:border-[var(--color-accent)]"
              />
            </label>

            {error && (
              <div className="dashboard-alert dashboard-alert--error rounded-xl border px-3 py-2 text-xs">
                {error}
              </div>
            )}

            {notice && (
              <div className="flex items-start gap-2 rounded-xl border border-[var(--color-success)]/40 bg-[var(--color-success)]/10 px-3 py-2 text-xs text-[var(--color-success)]">
                <CheckCircle2 className="mt-0.5 h-3.5 w-3.5 shrink-0" />
                <span>{notice}</span>
              </div>
            )}

            <button
              type="submit"
              disabled={busy || oauthBusy}
              className="flex w-full cursor-pointer items-center justify-center gap-2 rounded-xl bg-[var(--color-accent)] px-4 py-2.5 text-sm font-semibold text-[var(--color-accent-ink)] transition hover:brightness-105 disabled:cursor-not-allowed disabled:opacity-50"
            >
              {busy ? (
                <Loader2 className="h-4 w-4 animate-spin" />
              ) : mode === "signin" ? (
                <LogIn className="h-4 w-4" />
              ) : (
                <UserPlus className="h-4 w-4" />
              )}
              <span>
                {mode === "signin" ? "Sign in to Kakarot" : "Create account"}
              </span>
            </button>
          </form>
        </div>
      </div>
    </div>
  );
}
