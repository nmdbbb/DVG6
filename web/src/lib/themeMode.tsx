// Chế độ giao diện: "Sáng" (mặc định), "Tối", "Theo hệ thống". Chỉ là tùy chọn giao diện, lưu ở localStorage (không phải dữ liệu đăng nhập).
// Kết quả (light | dark) được ghi vào <html data-theme="...">; CSS và biểu đồ đều đọc từ đó.
import { createContext, type ReactNode, useCallback, useContext, useEffect, useLayoutEffect, useMemo, useState } from 'react';

export type ThemeMode = 'light' | 'dark' | 'system';
export type ResolvedTheme = 'light' | 'dark';

export const THEME_KEY = 'qtdl-theme';
export const MODE_LABEL: Record<ThemeMode, string> = { light: 'Sáng', dark: 'Tối', system: 'Theo hệ thống' };
const MODES: ThemeMode[] = ['light', 'dark', 'system'];
const DARK_QUERY = '(prefers-color-scheme: dark)';

export function readStoredMode(): ThemeMode {
  try {
    const v = localStorage.getItem(THEME_KEY);
    return MODES.includes(v as ThemeMode) ? (v as ThemeMode) : 'light';
  } catch {
    return 'light'; // localStorage bị chặn (chế độ riêng tư, chính sách trình duyệt)
  }
}

function systemPrefersDark(): boolean {
  try {
    return window.matchMedia(DARK_QUERY).matches;
  } catch {
    return false;
  }
}

export const resolve = (mode: ThemeMode): ResolvedTheme => (mode === 'system' ? (systemPrefersDark() ? 'dark' : 'light') : mode);

interface ThemeValue {
  mode: ThemeMode;
  resolved: ResolvedTheme;
  setMode: (m: ThemeMode) => void;
}

const ThemeContext = createContext<ThemeValue>({ mode: 'light', resolved: 'light', setMode: () => undefined });

export function ThemeProvider({ children }: { children: ReactNode }) {
  const [mode, setModeState] = useState<ThemeMode>(readStoredMode);
  const [resolved, setResolved] = useState<ResolvedTheme>(() => resolve(readStoredMode()));

  // Ghi data-theme TRƯỚC khi các effect của biểu đồ chạy (layout effect của cha chạy trước passive effect của con),
  // để chartTokens() luôn đọc đúng màu của chế độ mới.
  useLayoutEffect(() => {
    const el = document.documentElement;
    el.dataset.theme = resolved;
    el.style.colorScheme = resolved;
  }, [resolved]);

  useEffect(() => {
    setResolved(resolve(mode));
    if (mode !== 'system') return;
    let mq: MediaQueryList;
    try {
      mq = window.matchMedia(DARK_QUERY);
    } catch {
      return;
    }
    const on = () => setResolved(mq.matches ? 'dark' : 'light');
    mq.addEventListener('change', on);
    return () => mq.removeEventListener('change', on);
  }, [mode]);

  const setMode = useCallback((m: ThemeMode) => {
    setModeState(m);
    try {
      localStorage.setItem(THEME_KEY, m);
    } catch {
      /* không lưu được: vẫn đổi giao diện trong phiên này */
    }
  }, []);

  const value = useMemo(() => ({ mode, resolved, setMode }), [mode, resolved, setMode]);
  return <ThemeContext.Provider value={value}>{children}</ThemeContext.Provider>;
}

export const useTheme = (): ThemeValue => useContext(ThemeContext);
