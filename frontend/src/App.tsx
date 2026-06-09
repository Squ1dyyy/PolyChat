import { useEffect, useState } from "react";
import { getStoredToken, setUnauthorizedHandler, storeToken } from "./api";
import AuthScreen from "./AuthScreen";
import ChatScreen from "./ChatScreen";
import type { UserPublic } from "./types";

const USER_KEY = "fastapi-chat:user";

function loadUser(): UserPublic | null {
  const raw = localStorage.getItem(USER_KEY);
  if (!raw) return null;
  try {
    return JSON.parse(raw) as UserPublic;
  } catch {
    return null;
  }
}

export default function App() {
  // Восстанавливаем сессию: если токен и юзер сохранены, сразу заходим в чат.
  const [user, setUser] = useState<UserPublic | null>(() =>
    getStoredToken() ? loadUser() : null,
  );

  useEffect(() => {
    if (user) localStorage.setItem(USER_KEY, JSON.stringify(user));
    else localStorage.removeItem(USER_KEY);
  }, [user]);

  // Любой 401 от API (протухший/невалидный токен) — мгновенно на экран входа.
  useEffect(() => {
    setUnauthorizedHandler(() => setUser(null));
    return () => setUnauthorizedHandler(null);
  }, []);

  function handleAuth(token: string, u: UserPublic) {
    storeToken(token);
    setUser(u);
  }

  function handleLogout() {
    storeToken(null);
    setUser(null);
  }

  return (
    <div className="app-root">
      {user ? (
        <ChatScreen user={user} onLogout={handleLogout} />
      ) : (
        <AuthScreen onAuth={handleAuth} />
      )}
    </div>
  );
}
