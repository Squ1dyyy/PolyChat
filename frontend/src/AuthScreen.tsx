import { useState, type FormEvent } from "react";
import { api } from "./api";
import type { UserPublic } from "./types";

type Mode = "login" | "register";

interface Props {
  onAuth: (token: string, user: UserPublic) => void;
}

export default function AuthScreen({ onAuth }: Props) {
  const [mode, setMode] = useState<Mode>("login");
  const [login, setLogin] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function submit(e: FormEvent) {
    e.preventDefault();
    setError(null);
    setBusy(true);
    try {
      const resp =
        mode === "login"
          ? await api.login(login, password)
          : await api.register(login, password);
      onAuth(resp.access_token, resp.user);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="auth-shell">
      <div className="auth-bg" aria-hidden />
      <form className="auth-card" onSubmit={submit} key={mode}>
        <h1 className="auth-title">
          {mode === "login" ? "С возвращением" : "Добро пожаловать"}
        </h1>
        <p className="auth-sub">
          {mode === "login"
            ? "Войдите, чтобы продолжить разговор"
            : "Создайте аккаунт за минуту"}
        </p>

        <label className="field">
          <span>Логин</span>
          <input
            type="text"
            autoComplete="username"
            value={login}
            minLength={3}
            maxLength={50}
            required
            onChange={(e) => setLogin(e.target.value)}
            disabled={busy}
          />
        </label>

        <label className="field">
          <span>Пароль</span>
          <input
            type="password"
            autoComplete={
              mode === "login" ? "current-password" : "new-password"
            }
            value={password}
            minLength={8}
            maxLength={128}
            required
            onChange={(e) => setPassword(e.target.value)}
            disabled={busy}
          />
        </label>

        {error && <div className="auth-error">{error}</div>}

        <button className="primary-btn" type="submit" disabled={busy}>
          {busy ? (
            <span className="dots">
              <span /> <span /> <span />
            </span>
          ) : mode === "login" ? (
            "Войти"
          ) : (
            "Зарегистрироваться"
          )}
        </button>

        <button
          className="link-btn"
          type="button"
          onClick={() => {
            setMode(mode === "login" ? "register" : "login");
            setError(null);
          }}
          disabled={busy}
        >
          {mode === "login"
            ? "Нет аккаунта? Зарегистрироваться"
            : "Уже есть аккаунт? Войти"}
        </button>
      </form>
    </div>
  );
}
