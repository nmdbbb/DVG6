import { useId } from 'react';
import { MODE_LABEL, type ThemeMode, useTheme } from '../lib/themeMode';

const ORDER: ThemeMode[] = ['light', 'dark', 'system'];

/** Chọn giao diện Sáng / Tối / Theo hệ thống. Ô chọn có nhãn <label> để đọc được bằng trình đọc màn hình. */
export function ThemeToggle({ className }: { className?: string }) {
  const id = useId();
  const { mode, setMode } = useTheme();
  return (
    <div className={`theme-toggle${className ? ` ${className}` : ''}`}>
      <label htmlFor={id}>Giao diện</label>
      <select id={id} value={mode} onChange={(e) => setMode(e.target.value as ThemeMode)}>
        {ORDER.map((m) => (
          <option key={m} value={m}>
            {MODE_LABEL[m]}
          </option>
        ))}
      </select>
    </div>
  );
}
