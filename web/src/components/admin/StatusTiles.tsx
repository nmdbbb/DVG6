import type { ReactNode } from 'react';
import type { ApiResponse } from '../../api/client';
import { fmtDec } from '../../lib/analysisLabels';
import { MODE_LABEL, STATUS_LABEL } from '../../lib/adminLabels';
import { fmtAsOf, fmtInt } from '../../lib/format';
import type { ApiState } from '../../lib/useApi';
import { StatusBadge, type Tone } from '../QualityBadge';
import { StatCard } from '../StatCard';

export type SummaryRes = ApiState<ApiResponse<'/admin/summary'>>;

const BATCH_TONE: Record<string, Tone> = { success: 'good', failed: 'critical', running: 'neutral' };
const pct = (v: number | null | undefined) => (v == null ? '—' : `${fmtDec(v, 1)}%`);

export function StatusTiles({ res }: { res: SummaryRes }) {
  const d = res.data?.data;
  const b = d?.latest_batch;
  const q = d?.quality;
  const f = d?.reports;
  const m = d?.model;
  const common = { loading: res.loading && !res.data, error: res.error };

  const flowInfo = f
    ? `Mẫu số: ${fmtInt(f.raw_rows)} dòng raw. Ngoài phạm vi (năm nhận, loại vắc xin, không có triệu chứng): ${fmtInt(f.out_of_scope)} (${pct(f.pct_out_of_scope)}), không phải dữ liệu xấu. Loại do trùng lặp: ${fmtInt(f.deduplicated)} (${pct(f.pct_deduplicated)}). Còn lại trong core: ${fmtInt(f.core_reports)} (${pct(f.pct_core)}).`
    : undefined;

  let modelBadge: ReactNode = <StatusBadge tone="neutral">Chưa có mô hình</StatusBadge>;
  if (m?.active_model_version) {
    modelBadge =
      m.shift_alerts > 0 ? (
        <StatusBadge tone="warning">{`${m.shift_alerts} cảnh báo`}</StatusBadge>
      ) : (
        <StatusBadge tone="good">Không có cảnh báo</StatusBadge>
      );
  }

  return (
    <div className="stats admin-tiles">
      <StatCard
        label="Lô nạp gần nhất"
        {...common}
        value={b ? <span className="stat-sub">{b.source_name}</span> : 'Chưa có lô'}
        hint={
          b && (
            <>
              <StatusBadge tone={BATCH_TONE[b.status] ?? 'neutral'}>{STATUS_LABEL[b.status] ?? b.status}</StatusBadge>
              <div>
                Nạp lúc {fmtAsOf(b.started_at)} · {MODE_LABEL[b.source_mode] ?? b.source_mode}
              </div>
            </>
          )
        }
      />
      <StatCard
        label="Cổng chất lượng"
        {...common}
        value={q ? `${fmtInt(q.n_passed)}/${fmtInt(q.n_checks)}` : 'Chưa chạy'}
        info="Số check đạt trên tổng số check của lần chạy quality gần nhất. Check mức error không đạt thì cổng chặn pipeline."
        hint={
          q && (
            <>
              {q.passed ? <StatusBadge tone="good">Đạt</StatusBadge> : <StatusBadge tone="critical">Không đạt</StatusBadge>}
              <div>
                {fmtInt(q.n_error_failed)} lỗi · {fmtInt(q.n_warning_failed)} cảnh báo · {fmtAsOf(q.ran_at)}
              </div>
            </>
          )
        }
      />
      <StatCard
        label="Báo cáo loại do trùng lặp"
        {...common}
        value={f ? pct(f.pct_deduplicated) : '—'}
        info={flowInfo}
        hint={
          f && (
            <>
              <StatusBadge tone="neutral">{`${pct(f.pct_deduplicated)} bị loại`}</StatusBadge>
              <div>
                {fmtInt(f.deduplicated)} báo cáo trùng trên {fmtInt(f.raw_rows)} dòng raw.
              </div>
              <div>
                Ngoài phạm vi: {fmtInt(f.out_of_scope)} ({pct(f.pct_out_of_scope)}), do lọc phạm vi, không phải dữ liệu lỗi.
              </div>
            </>
          )
        }
      />
      <StatCard
        label="Mô hình đang chạy"
        {...common}
        value={<span className="stat-sub">{m?.active_model_version ?? 'Chưa có'}</span>}
        hint={
          m && (
            <>
              {modelBadge}
              {m.current_window && <div>Cửa sổ hiện tại: {m.current_window}</div>}
              <a href="#model">Xem theo dõi mô hình</a>
            </>
          )
        }
      />
    </div>
  );
}
