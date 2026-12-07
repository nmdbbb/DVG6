// Phiên đăng nhập. Chỉ dùng sessionStorage (mất khi đóng tab); không localStorage, không đưa token vào URL/log.
import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from 'react';
import { setAuthBridge, type LoginResult, type Role } from '../api/client';

export interface Session {
  token: string;
  role: Role;
  displayName: string;
  expiresAt: number; // epoch ms
}

interface AuthValue {
  session: Session | undefined;
  login: (r: LoginResult) => void;
  logout: () => void;
}

const KEY = 'qtdl.session';

function load(): Session | undefined {
  try {
    const raw = sessionStorage.getItem(KEY);
    if (!raw) return undefined;
    const s = JSON.parse(raw) as Session;
    if (!s.token || (s.role !== 'doctor' && s.role !== 'admin') || !(s.expiresAt > Date.now())) {
      sessionStorage.removeItem(KEY);
      return undefined;
    }
    return s;
  } catch {
    return undefined;
  }
}

function save(s: Session | undefined): void {
  try {
    if (s) sessionStorage.setItem(KEY, JSON.stringify(s));
    else sessionStorage.removeItem(KEY);
  } catch {
    /* sessionStorage bị chặn: phiên chỉ sống trong bộ nhớ */
  }
}

const Ctx = createContext<AuthValue | undefined>(undefined);

export function AuthProvider({ children }: { children: ReactNode }) {
  const [session, setSession] = useState<Session | undefined>(load);

  const logout = useCallback(() => {
    save(undefined);
    setSession(undefined);
  }, []);

  const login = useCallback((r: LoginResult) => {
    const s: Session = {
      token: r.access_token,
      role: r.role,
      displayName: r.display_name,
      expiresAt: new Date(r.expires_at).getTime(),
    };
    save(s);
    setSession(s);
  }, []);

  // Cầu nối cho client.ts: gắn token và xử lý 401. Gán trong render để request đầu tiên đã có token.
  setAuthBridge({ getToken: () => session?.token, onUnauthorized: logout });

  // Tự đăng xuất đúng lúc hết hạn. setTimeout tối đa ~24,8 ngày; token sống ngắn hơn nhiều.
  useEffect(() => {
    if (!session) return;
    const ms = session.expiresAt - Date.now();
    if (ms <= 0) {
      logout();
      return;
    }
    const t = window.setTimeout(logout, Math.min(ms, 2 ** 31 - 1));
    return () => window.clearTimeout(t);
  }, [session, logout]);

  const value = useMemo(() => ({ session, login, logout }), [session, login, logout]);
  return <Ctx.Provider value={value}>{children}</Ctx.Provider>;
}

export function useAuth(): AuthValue {
  const v = useContext(Ctx);
  if (!v) throw new Error('useAuth phải nằm trong AuthProvider');
  return v;
}
