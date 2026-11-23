import { KeyRound, LogIn, UserPlus, Zap } from "lucide-react";
import { useEffect, useState, type FormEvent } from "react";
import { apiFetch, errorText, postJson } from "../lib/api";
import type { User } from "../types";
import { Button, Notice } from "./ui";

type AuthConfig = { registration_open: boolean; first_user: boolean };

export function LoginScreen({ onSignedIn }: { onSignedIn: (user: User) => void }) {
  const [mode, setMode] = useState<"login" | "register">("login");
  const [config, setConfig] = useState<AuthConfig | null>(null);
  const [username, setUsername] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    apiFetch("/auth/config")
      .then((data: AuthConfig) => {
        setConfig(data);
        if (data.first_user) setMode("register");
      })
      .catch((e) => setError(errorText(e)));
  }, []);

  async function submit(event: FormEvent) {
    event.preventDefault();
    setBusy(true);
    setError("");
    try {
      const data = await postJson(mode === "login" ? "/auth/login" : "/auth/register", { username, password });
      onSignedIn(data.user); // the session itself is an HttpOnly cookie set by the server
    } catch (e) {
      setError(errorText(e));
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="auth-page">
      <form className="auth-card" onSubmit={submit}>
        <div className="auth-brand">
          <div className="brand-logo">
            <Zap size={20} />
          </div>
          <div>
            <h1>Offline AI Workbench</h1>
            <p>Private, local AI development suite</p>
          </div>
        </div>

        {config?.first_user && (
          <Notice tone="info">Welcome! Create the first account — it becomes the administrator.</Notice>
        )}

        {config?.registration_open && !config.first_user && (
          <div className="segmented auth-tabs">
            <button type="button" className={mode === "login" ? "active" : ""} onClick={() => setMode("login")}>
              <LogIn size={15} /> Sign in
            </button>
            <button type="button" className={mode === "register" ? "active" : ""} onClick={() => setMode("register")}>
              <UserPlus size={15} /> Create account
            </button>
          </div>
        )}

        <div className="field">
          <label htmlFor="auth-username">Username</label>
          <input
            id="auth-username"
            autoComplete="username"
            value={username}
            onChange={(e) => setUsername(e.target.value)}
            autoFocus
            required
          />
        </div>
        <div className="field">
          <label htmlFor="auth-password">
            <KeyRound size={14} /> Password
          </label>
          <input
            id="auth-password"
            type="password"
            autoComplete={mode === "login" ? "current-password" : "new-password"}
            value={password}
            onChange={(e) => setPassword(e.target.value)}
            minLength={mode === "register" ? 8 : undefined}
            required
          />
          {mode === "register" && <small>At least 8 characters.</small>}
        </div>

        {error && <div className="auth-error">{error}</div>}

        <Button
          type="submit"
          variant="primary"
          size="lg"
          icon={mode === "login" ? LogIn : UserPlus}
          loading={busy}
          id="auth-submit-btn"
        >
          {mode === "login" ? "Sign in" : config?.first_user ? "Create admin account" : "Create account"}
        </Button>
        {config && !config.registration_open && (
          <p className="muted small auth-footnote">New accounts are created by an administrator.</p>
        )}
      </form>
    </div>
  );
}
