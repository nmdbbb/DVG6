import type { ReactNode } from 'react';

interface Props {
  label: string;
  value: ReactNode;
  hint?: ReactNode;
  /** Định nghĩa ngắn, hiện ở tooltip của dấu ⓘ (cũng đọc được bằng bàn phím/trình đọc màn hình). */
  info?: string;
  loading?: boolean;
  error?: string;
}

export function StatCard({ label, value, hint, info, loading, error }: Props) {
  return (
    <div className="stat" aria-busy={loading || undefined}>
      <div className="stat-label">
        {label}
        {info && (
          <span className="info" tabIndex={0} role="note" title={info} aria-label={`${label}: ${info}`}>
            ⓘ
          </span>
        )}
      </div>
      <div className="stat-value">{error ? '—' : loading && value == null ? '…' : value}</div>
      {error ? <div className="stat-hint error">Lỗi: {error}</div> : hint && <div className="stat-hint">{hint}</div>}
    </div>
  );
}
