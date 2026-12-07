import { StatCard } from '../StatCard';
import { fmtInt } from '../../lib/format';
import { describeFilters, fmtPctPts, fmtRange } from '../../lib/exploreLabels';
import { useExplore } from './context';

const SERIOUS_DEF =
  'Báo cáo nghiêm trọng = có ít nhất một trong: nhập viện, đe dọa tính mạng, khuyết tật, tử vong. ' +
  'Đi cấp cứu không được tính. Đây là cờ ghi trong báo cáo, không phải kết luận nhân quả.';

const sign = (n: number) => (n > 0 ? '+' : n < 0 ? '−' : '');

/** Bốn thẻ số của kỳ hiệu lực (kỳ được ghi một lần ở tiêu đề trang, không lặp lại ở đây). */
export function StatCards({ currentOnly = false }: { currentOnly?: boolean }) {
  const { trend, summary, noData, applied, period } = useExplore();
  const prev = period.data?.data.previous;
  const active = describeFilters(applied);
  const t = trend.data?.data;
  const s = summary.data?.data;
  const loading = trend.loading || summary.loading;

  const delta = t && !noData ? t.delta : undefined;
  const deltaValue =
    delta == null ? undefined : (
      <>
        {sign(delta)}
        {fmtInt(Math.abs(delta))}
        {t?.delta_pct != null && (
          <span className="stat-sub">
            {' '}
            ({sign(t.delta_pct)}
            {fmtPctPts(Math.abs(t.delta_pct))})
          </span>
        )}
      </>
    );

  return (
    <div className="stats">
      <StatCard
        label="Báo cáo trong kỳ"
        value={t && !noData ? fmtInt(t.total) : undefined}
        hint={t && !noData ? (active.length ? `Đang lọc: ${active.join(' · ')}` : 'Chưa áp bộ lọc nào') : undefined}
        loading={loading}
        error={trend.error}
      />
      {!currentOnly && <>
      <StatCard
        label="Kỳ trước"
        value={t && !noData ? fmtInt(t.previous_total) : undefined}
        hint={t && !noData && prev?.start && prev.end ? `${fmtRange(prev.start, prev.end)}${active.length ? ' · cùng bộ lọc' : ''}` : undefined}
        loading={loading}
        error={trend.error}
      />
      <StatCard
        label="Thay đổi"
        value={deltaValue}
        hint={
          t && !noData ? (t.delta_pct == null ? 'Kỳ trước không có báo cáo nên không tính được %' : 'so với kỳ trước') : undefined
        }
        loading={loading}
        error={trend.error}
      />
      </>}
      <StatCard
        label="Báo cáo nghiêm trọng"
        info={SERIOUS_DEF}
        value={s && !noData ? fmtPctPts(s.serious_pct) : undefined}
        hint={s && !noData ? `${fmtInt(s.serious_reports)} / ${fmtInt(s.reports)} báo cáo trong kỳ` : undefined}
        loading={loading}
        error={summary.error}
      />
    </div>
  );
}
