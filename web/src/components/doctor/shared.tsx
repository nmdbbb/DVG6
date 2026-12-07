import type { ReactNode } from 'react';
import type { ApiResponse } from '../../api/client';
import { fmtDec } from '../../lib/analysisLabels';
import { fmtInt } from '../../lib/format';
import type { ApiState } from '../../lib/useApi';
import type { CardState } from '../ChartCard';

export type ProfileRes = ApiState<ApiResponse<'/doctor/symptom-profile'>>;

/** Một lần gọi API nuôi bốn card; chỉ hiện khung tải khi chưa có dữ liệu cũ (đổi chiều so sánh không làm nháy cả trang). */
export const cardState = (res: ProfileRes): CardState => ({ loading: res.loading && !res.data, error: res.error });

export const SMALL_SAMPLE_WARNING = 'Ít báo cáo, kết quả không ổn định.';

export const pct = (v: number | null | undefined, digits = 1): string => (v == null ? '—' : `${fmtDec(v, digits)}%`);

/** "x% · a/n" */
export const share = (v: { pct: number | null; n_reports: number; denominator: number }): string =>
  `${pct(v.pct)} · ${fmtInt(v.n_reports)}/${fmtInt(v.denominator)}`;

export function NoReports({ children }: { children?: ReactNode }) {
  return <p className="muted card-empty">{children ?? 'Không có báo cáo nào khớp triệu chứng và bối cảnh đã chọn.'}</p>;
}

export function Skeleton() {
  return <div className="skeleton" aria-label="Đang tải" />;
}

/** Thanh ngang x% (CSS) kèm chú thích; `value` là phần trăm 0-100. */
export function HBar({ label, value, caption, strong }: { label: ReactNode; value: number | null; caption: ReactNode; strong?: boolean }) {
  const width = value == null ? 0 : Math.max(0, Math.min(100, value));
  return (
    <li className={strong ? 'hbar hbar-strong' : 'hbar'}>
      <span className="hbar-label">{label}</span>
      <span className="hbar-track" aria-hidden="true">
        <span className="hbar-fill" style={{ width: `${width}%` }} />
      </span>
      <span className="hbar-caption">{caption}</span>
    </li>
  );
}
