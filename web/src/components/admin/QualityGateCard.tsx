import { Link } from 'react-router-dom';
import { apiGet } from '../../api/client';
import { fmtAsOf, fmtInt } from '../../lib/format';
import { useApi } from '../../lib/useApi';
import { ChartCard } from '../ChartCard';
import { checkKind, QualityBadge, StatusBadge } from '../QualityBadge';
import type { SummaryRes } from './StatusTiles';

/** Tóm tắt lần chạy quality mới nhất: check không đạt (error trước, rồi warning) và liên kết sang /pipeline. */
export function QualityGateCard({ summary }: { summary: SummaryRes }) {
  const failed = useApi(() => apiGet('/meta/quality', { query: { status: 'failed' } }), 'admin:quality:failed');
  const q = summary.data?.data.quality;
  const checks = failed.data?.data ?? [];
  return (
    <ChartCard
      title="Cổng chất lượng gần nhất"
      subtitle={
        q
          ? `Lần chạy lúc ${fmtAsOf(q.ran_at)}: ${fmtInt(q.n_passed)}/${fmtInt(q.n_checks)} check đạt. Check mức lỗi không đạt thì cổng chặn pipeline.`
          : 'Chưa có lần chạy quality nào.'
      }
      n={q ? `${fmtInt(q.n_checks)} check` : undefined}
      meta={failed.data?.meta}
      state={{ loading: (summary.loading && !summary.data) || (failed.loading && !failed.data), error: summary.error ?? failed.error }}
    >
      {!q ? (
        <p className="muted card-empty">Chưa có kết quả chất lượng. Chạy make quality.</p>
      ) : (
        <>
          <p>
            {q.passed ? <StatusBadge tone="good">Cổng: Đạt</StatusBadge> : <StatusBadge tone="critical">Cổng: Không đạt</StatusBadge>}{' '}
            <span className="muted">
              {fmtInt(q.n_error_failed)} lỗi · {fmtInt(q.n_warning_failed)} cảnh báo
            </span>
          </p>
          {checks.length === 0 ? (
            <p className="muted">Không có check nào không đạt.</p>
          ) : (
            <ul className="plain-list">
              {checks.map((c) => (
                <li key={c.check_name}>
                  <QualityBadge kind={checkKind(c.passed, c.severity)} /> <strong>{c.check_name}</strong>
                  {c.message && <span className="muted"> — {c.message}</span>}
                </li>
              ))}
            </ul>
          )}
          <p>
            <Link to="/pipeline">Xem toàn bộ check ở trang Sức khỏe pipeline →</Link>
          </p>
        </>
      )}
    </ChartCard>
  );
}
