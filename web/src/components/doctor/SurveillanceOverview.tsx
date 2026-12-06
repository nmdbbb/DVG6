import { useState } from 'react';
import { Link, useSearchParams } from 'react-router-dom';
import { apiGet } from '../../api/client';
import type { components } from '../../api/schema';
import type { SharedQuery } from '../../lib/exploreFilters';
import { DIM_LABEL, fmtDay, fmtMonth, fmtPctPts, fmtRange, valueLabel } from '../../lib/exploreLabels';
import { fmtInt } from '../../lib/format';
import { useApi } from '../../lib/useApi';
import type { PageQuery } from '../explore/context';

type Dashboard = components['schemas']['Surveillance'];
type Group = 'age_group' | 'sex';
type Metric = 'reports' | 'serious';
type ReportLink = (patch?: Partial<SharedQuery>) => { pathname: string; search: string };

export type OverviewReturn = { overviewSearch: string };

const METRICS = { reports: 'Tổng số báo cáo', serious: 'Báo cáo có cờ nghiêm trọng' };
const GROUPS = ['age_group', 'sex'] as const;

function periodText(period: Dashboard['current'] | Dashboard['previous']) {
  return period?.start && period.end ? fmtRange(period.start, period.end) : 'Chưa đủ dữ liệu để đối chiếu';
}

function rangeQuery(period: Dashboard['current']): Partial<SharedQuery> {
  return { recv_from: period.start ?? undefined, recv_to: period.end ?? undefined };
}

function signed(n: number, format: (value: number) => string = fmtInt) {
  return n > 0 ? `+${format(n)}` : format(n);
}

export function countChange(current: number, previous: number) {
  const delta = current - previous;
  const pct = previous ? signed(100 * delta / previous, fmtPctPts) : 'không xác định tỷ lệ';
  return `${signed(delta)} · ${pct}`;
}

export function OverviewTrend({ data, link, returnTo }: {
  data: Dashboard; link: ReportLink; returnTo: OverviewReturn;
}) {
  const [byWeek, setByWeek] = useState(false);
  const buckets = byWeek ? data.weeks : data.months;
  const unit = byWeek ? 'tuần' : 'tháng';
  const peak = Math.max(1, ...buckets.map((bucket) => bucket.reports ?? 0));
  const power = 10 ** Math.floor(Math.log10(peak / 4));
  const step = Math.max(1, ([1, 2, 2.5, 5, 10].find((n) => n * power >= peak / 4) ?? 10) * power);
  const maximum = Math.max(1, Math.ceil(peak / step)) * step;
  const ticks = Array.from({ length: maximum / step + 1 }, (_, i) => i * step);
  const labelEvery = byWeek ? Math.max(1, Math.ceil(buckets.length / 8)) : 1;
  const hasPartial = buckets.some((bucket) => bucket.partial && bucket.reports != null);
  const hasMissing = buckets.some((bucket) => bucket.reports == null);
  return (
    <section className="card surveillance-section overview-trend">
      <div className="surveillance-section-head">
        <h2>Báo cáo theo {unit} nhận</h2>
        <div className="seg" role="group" aria-label="Độ phân giải thời gian">
          <button type="button" className={!byWeek ? 'on' : undefined} aria-pressed={!byWeek} onClick={() => setByWeek(false)}>Tháng</button>
          <button type="button" className={byWeek ? 'on' : undefined} aria-pressed={byWeek} onClick={() => setByWeek(true)}>Tuần</button>
        </div>
      </div>
      <p className="muted chart-copy">Ngày nhận {periodText(data.current)} · {fmtInt(data.reports)} báo cáo sau lọc. Chọn một cột để mở báo cáo.</p>
      <p className="overview-source">Kỳ đối chiếu · {periodText(data.previous)}</p>
      <div className="surveillance-chart-scroll">
        <div className="surveillance-week-plot" style={{ minWidth: Math.max(272, 60 + buckets.length * (byWeek ? 26 : 70)) }}>
          <div className="surveillance-week-scale" aria-hidden="true">
            {ticks.map((count) => <span key={count} style={{ bottom: `${100 * count / maximum}%` }}>{fmtInt(count)}</span>)}
          </div>
          <div className="surveillance-week-grid" aria-hidden="true">
            {ticks.map((count) => <i key={count} style={{ bottom: `${100 * count / maximum}%` }} />)}
          </div>
          <ol className="surveillance-weeks" aria-label={`Số báo cáo theo ${unit}`}>
            {buckets.map((bucket, index) => {
              const { start, end, reports, partial } = bucket;
              const label = `${fmtRange(start, end)} · ${reports == null ? 'Ngoài phạm vi kho' : `${fmtInt(reports)} báo cáo`}${partial && reports != null ? ' · Kỳ con chưa đủ' : ''}`;
              const classes = `surveillance-week${partial ? ' overview-partial' : ''}`;
              return <li key={start}>
                {reports != null && reports > 0 ? <Link className={classes} title={label} aria-label={label}
                  to={link({ recv_from: start, recv_to: end })} state={returnTo}>
                  <span className="surveillance-bar" style={{ height: `${100 * reports / maximum}%` }}>
                    {!byWeek && <span className="overview-bar-count" aria-hidden="true">{fmtInt(reports)}</span>}
                  </span>
                  <span className="surveillance-week-tip" aria-hidden="true">{label}</span>
                </Link> : <span className={classes} title={label} aria-label={label} role="img">
                  <span className="overview-bar-empty">{reports === 0 ? '0' : '—'}</span>
                </span>}
                <span className="surveillance-week-date" aria-hidden="true">
                  {index % labelEvery === 0 ? byWeek ? fmtDay(start).slice(0, 5) : fmtMonth(start) : '\u00a0'}
                </span>
              </li>;
            })}
          </ol>
        </div>
      </div>
      {(hasPartial || hasMissing) && <p className="muted chart-copy">
        {hasPartial && 'Cột nét chéo là tháng hoặc tuần chỉ có một phần trong khoảng xem.'}{' '}
        {hasMissing && 'Dấu — đánh dấu khoảng ngoài phạm vi dữ liệu trong kho.'}
      </p>}
    </section>
  );
}

function Ratio({ serious, total }: { serious: number; total: number }) {
  return <>{fmtInt(serious)} / {fmtInt(total)} · {fmtPctPts(total ? (100 * serious) / total : null)}</>;
}

function GroupBreakdown({ scope, data, groupBy, metric, asOf, link, returnTo }: {
  scope: PageQuery; data: Dashboard; groupBy: Group; metric: Metric; asOf?: string | null;
  link: ReportLink; returnTo: OverviewReturn;
}) {
  const result = useApi(() => apiGet('/surveillance/overview/changes', { query: { ...scope, group_by: groupBy } }),
    JSON.stringify([scope, groupBy, asOf]));
  if (result.loading) return <p role="status">Đang đối chiếu nhóm báo cáo…</p>;
  if (result.error) return <p className="error" role="alert">{result.error}</p>;
  const details = result.data?.data;
  const previousPeriod = details?.previous;
  if (!details || !previousPeriod || !data.previous) return null;
  const rows = details.groups.map((row) => ({
    value: row.value,
    current: metric === 'reports' ? row.current_reports : row.current_serious,
    previous: metric === 'reports' ? row.previous_reports : row.previous_serious,
  })).sort((a, b) => Math.abs(b.current - b.previous) - Math.abs(a.current - a.previous));
  const current = rows.reduce((sum, row) => sum + row.current, 0);
  const previous = rows.reduce((sum, row) => sum + row.previous, 0);
  if (result.data?.meta.as_of !== asOf || current !== (metric === 'reports' ? data.reports : data.serious) ||
      previous !== (metric === 'reports' ? data.previous_reports : data.previous_serious)) {
    return <p role="status">Các số liệu chưa khớp cùng mốc cập nhật. Tải lại trang để kiểm tra.</p>;
  }
  const extra: Partial<SharedQuery> = metric === 'serious' ? { severity: 'serious' } : {};
  return <div className="surveillance-table-scroll"><table className="overview-comparison-table" aria-label="Nhóm đóng góp vào chênh lệch">
    <thead><tr><th scope="col">{DIM_LABEL[groupBy]}</th><th scope="col">Kỳ trước</th>
      <th scope="col">Kỳ đang xem</th><th scope="col">Chênh lệch</th></tr></thead>
    <tbody>{rows.map(({ value, current: currentCount, previous: previousCount }) => {
      const label = valueLabel(groupBy, value);
      const patch = { ...extra, [groupBy]: value };
      return <tr key={value}><th scope="row">{label}</th>
        <td>{previousCount > 0 ? <Link to={link({ ...rangeQuery(previousPeriod), ...patch })} state={returnTo}
          aria-label={`${label}, kỳ trước, ${fmtInt(previousCount)} báo cáo`}>{fmtInt(previousCount)}</Link> : '0'}</td>
        <td>{currentCount > 0 ? <Link to={link({ ...rangeQuery(details.current), ...patch })} state={returnTo}
          aria-label={`${label}, kỳ đang xem, ${fmtInt(currentCount)} báo cáo`}>{fmtInt(currentCount)}</Link> : '0'}</td>
        <td>{signed(currentCount - previousCount)}</td>
      </tr>;
    })}</tbody>
    <tfoot><tr><th scope="row">Tổng</th><td>{fmtInt(previous)}</td><td>{fmtInt(current)}</td>
      <td>{signed(current - previous)}</td></tr></tfoot>
  </table></div>;
}

export function OverviewComparison({ scope, data, asOf, link, returnTo, open, onToggle }: {
  scope: PageQuery; data: Dashboard; asOf?: string | null; link: ReportLink; returnTo: OverviewReturn;
  open: boolean; onToggle: (open: boolean) => void;
}) {
  const [params, setParams] = useSearchParams();
  const group = params.get('overview_group') === 'sex' ? 'sex' : 'age_group';
  const metric = params.get('overview_metric') === 'serious' ? 'serious' : 'reports';
  const select = (key: string, value: string) => setParams((old) => {
    const next = new URLSearchParams(old);
    next.set(key, value);
    return next;
  }, { replace: true });
  const previous = data.previous;
  const previousReports = data.previous_reports;
  const previousSerious = data.previous_serious;
  const rateDelta = previousReports && data.reports && previousSerious != null
    ? 100 * (data.serious / data.reports - previousSerious / previousReports) : null;
  return <details className="card surveillance-section overview-comparison" open={open}
    onToggle={(event) => onToggle(event.currentTarget.open)}>
    <summary>Vì sao số báo cáo thay đổi?</summary>
    {open && (previous && previousReports != null && previousSerious != null ? <>
      <dl className="overview-periods">
        <div><dt>Kỳ trước</dt><dd>{periodText(previous)}</dd></div>
        <div><dt>Kỳ đang xem</dt><dd>{periodText(data.current)}</dd></div>
      </dl>
      <p className="muted chart-copy">Hai kỳ dùng cùng bộ lọc trên dữ liệu hiện có. Kỳ theo tháng trọn vẹn so với cùng số tháng lịch liền trước. Kỳ lẻ so với cùng số ngày.</p>
      <div className="surveillance-table-scroll"><table className="overview-comparison-table" aria-label="Số liệu hai kỳ">
        <thead><tr><th scope="col">Chỉ số</th><th scope="col">Kỳ trước</th>
          <th scope="col">Kỳ đang xem</th><th scope="col">Chênh lệch</th></tr></thead>
        <tbody><tr><th scope="row">Báo cáo sau lọc</th><td>{fmtInt(previousReports)}</td>
          <td>{fmtInt(data.reports)}</td><td>{countChange(data.reports, previousReports)}</td></tr>
          <tr><th scope="row">Tỷ trọng có cờ nghiêm trọng</th>
            <td><Ratio serious={previousSerious} total={previousReports} /></td>
            <td><Ratio serious={data.serious} total={data.reports} /></td>
            <td>{rateDelta == null ? '—' : `${signed(rateDelta, (n) => n.toLocaleString('vi-VN', { maximumFractionDigits: 2 }))} điểm %`}</td></tr>
        </tbody>
      </table></div>
      <p className="muted chart-copy">Các cờ ở mục Tổng quan gồm nhập viện, đe dọa tính mạng, khuyết tật và tử vong.</p>
      <div className="overview-compare-controls">
        <label>Chỉ số cần giải thích<select value={metric} onChange={(e) => select('overview_metric', e.target.value)}>
          {Object.entries(METRICS).map(([key, label]) => <option key={key} value={key}>{label}</option>)}
        </select></label>
        <label>Phân theo<select value={group} onChange={(e) => select('overview_group', e.target.value)}>
          {GROUPS.map((key) => <option key={key} value={key}>{DIM_LABEL[key]}</option>)}
        </select></label>
      </div>
      <p className="muted chart-copy">Bấm số của từng nhóm để mở các báo cáo tương ứng và chọn ca lập hồ sơ.</p>
      <GroupBreakdown key={group} scope={scope} data={data} groupBy={group} metric={metric} asOf={asOf} link={link} returnTo={returnTo} />
    </> : <p className="muted chart-copy">Kho chưa bao phủ đủ cả kỳ đang xem và kỳ liền trước. Chọn một khoảng ngày có đủ dữ liệu ở cả hai kỳ để đối chiếu.</p>)}
  </details>;
}
