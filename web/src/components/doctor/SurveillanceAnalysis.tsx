import { useState } from 'react';
import { Link } from 'react-router-dom';
import { apiGet } from '../../api/client';
import { OUTCOMES, type SharedQuery } from '../../lib/exploreFilters';
import { DIM_LABEL, fmtPctPts, OUTCOME_LABEL, valueLabel } from '../../lib/exploreLabels';
import { fmtInt } from '../../lib/format';
import { activeQuestion, QUESTIONS } from '../../lib/surveillanceNavigation';
import { ErrorBoundary } from '../ErrorBoundary';
import { EdaBars } from '../explore/EdaBars';
import { EdaTab } from '../explore/EdaComparison';
import { ExtraEdaTab, isExtraWorkflow } from '../explore/ExtraEda';
import { type PageQuery, useExplore, useExploreApi } from '../explore/context';
import { CohortProfile } from './SurveillanceAnalytics';
import { UC8Outcomes } from './UC8Outcomes';

const EXTRA_GROUPS = ['state_code', 'vaccine_type', 'lot'] as const;
type ExtraGroup = (typeof EXTRA_GROUPS)[number];

function reports(q: PageQuery, patch: Partial<SharedQuery>, eda: 'A10' | 'A12', group?: ExtraGroup, outcomeLevel?: 'total') {
  const params = new URLSearchParams({ view: 'reports', report_origin: 'analysis', eda });
  if (group) params.set('group_by', group);
  if (outcomeLevel) params.set('outcome_level', outcomeLevel);
  for (const [key, value] of Object.entries({ ...q, ...patch })) if (value) params.set(key, value);
  return { pathname: '/doctor', search: params.toString() };
}

function ExtraGroupTable({ q, group }: { q: PageQuery; group: ExtraGroup }) {
  const response = useExploreApi((query) => apiGet('/surveillance/groups', { query: { ...query, group_by: group } }),
    'analysis:groups:' + group);
  if (response.loading) return <p role="status">Đang tải nhóm báo cáo…</p>;
  if (response.error) return <p className="error" role="alert">{response.error}</p>;
  const rows = response.data?.data ?? [];
  if (!rows.length) return <p>Không có báo cáo theo bộ lọc.</p>;
  return <div className="surveillance-table-scroll"><table>
    <thead><tr><th scope="col">{DIM_LABEL[group]}</th>
      <th scope="col">{q.symptom ? 'Có biến cố / Tổng nhóm' : 'Số báo cáo'}</th></tr></thead>
    <tbody>{rows.map((row) => (
      <tr key={row.value}><th scope="row">{valueLabel(group, row.value)}</th>
        <td><Link to={reports(q, { [group]: row.value }, 'A12', group)}>
          {q.symptom ? `${fmtInt(row.reports)} / ${fmtInt(row.denominator)} · ${fmtPctPts(row.denominator ? 100 * row.reports / row.denominator : null)}`
            : fmtInt(row.reports)}
        </Link></td>
      </tr>
    ))}</tbody>
  </table></div>;
}

function ExtraGroups() {
  const { q, params, setParam } = useExplore();
  const [open, setOpen] = useState(() => EXTRA_GROUPS.some((group) => group === params.get('group_by')));
  if (!q) return null;
  const groups = q.exclude_product ? [EXTRA_GROUPS[0]] : EXTRA_GROUPS;
  const group = groups.find((dimension) => dimension === params.get('group_by')) ?? groups[0];

  return <details className="card surveillance-section" open={open} onToggle={(event) => setOpen(event.currentTarget.open)}>
    <summary>Tra báo cáo theo bang, loại vắc xin hoặc mã lô</summary>
    {open && <>
      <label className="eda-selector">Phân nhóm tra cứu
        <select aria-label="Phân nhóm tra cứu" value={group} onChange={(e) => setParam('group_by', e.target.value)}>
          {groups.map((item) => <option key={item} value={item}>{DIM_LABEL[item]}</option>)}
        </select>
      </label>
      <ExtraGroupTable key={JSON.stringify([group, q])} q={q} group={group} />
    </>}
  </details>;
}

function OutcomeTotals() {
  const { q, period } = useExplore();
  const previous = period.data?.data.previous;
  const bounds = period.data?.data;
  const previousDates = previous?.start && previous.end && bounds?.data_min && bounds.data_max &&
    previous.start >= bounds.data_min && q && q.recv_to <= bounds.data_max
    ? { recv_from: previous.start, recv_to: previous.end } : undefined;
  const current = useExploreApi((query) => apiGet('/explore/summary', { query }), 'outcomes:all');
  const baseline = useExploreApi(async (query) => previousDates ?
    apiGet('/explore/summary', { query: { ...query, ...previousDates } }) : undefined,
  'outcomes:previous:' + JSON.stringify(previousDates));
  const now = current.data?.data;
  const before = previousDates && !baseline.loading ? baseline.data?.data : undefined;
  const value = (n: number, total: number) => `${fmtInt(n)} / ${fmtInt(total)} · ${fmtPctPts(total ? 100 * n / total : null)}`;

  if (current.error) return <p role="alert" className="error">{current.error}</p>;
  if (current.loading || !q || !now) return <p role="status">Đang tải kết cục…</p>;
  return <section className="card surveillance-section">
    <h2>Kết cục trong nhóm đã chọn</h2>
    <p className="muted">Tỷ trọng trên số báo cáo của mỗi kỳ. Một báo cáo có thể ghi nhiều kết cục.</p>
    {!previousDates && <p className="muted">Kho chưa bao phủ đủ kỳ liền trước.</p>}
    {now.reports > 0 && <EdaBars title="Tỷ trọng kết cục của toàn nhóm trong kỳ đang xem"
      rows={OUTCOMES.map((outcome) => ({
        label: OUTCOME_LABEL[outcome],
        value: 100 * now[outcome] / now.reports,
        detail: `${fmtInt(now[outcome])} / ${fmtInt(now.reports)} báo cáo`,
      }))} unit="percentage" axisName="Tỷ trọng báo cáo có cờ kết cục" max={100} />}
    {baseline.error && <p role="alert" className="error">{baseline.error}</p>}
    <div className="surveillance-table-scroll"><table>
      <thead><tr><th scope="col">Kết cục</th><th scope="col">Kỳ đang xem</th>
        {before && <><th scope="col">Kỳ trước</th><th scope="col">Chênh lệch điểm %</th></>}</tr></thead>
      <tbody>{OUTCOMES.map((outcome) => {
        const delta = now.reports && before?.reports ?
          100 * (now[outcome] / now.reports - before[outcome] / before.reports) : null;
        const canDrill = !q.outcome || q.outcome === outcome;
        return <tr key={outcome}>
          <th scope="row">{OUTCOME_LABEL[outcome]}</th>
          <td>{canDrill ? <Link to={reports(q, { outcome }, 'A10', undefined, 'total')}>{value(now[outcome], now.reports)}</Link> : value(now[outcome], now.reports)}</td>
          {before && <><td>{canDrill ? <Link to={reports(q, { ...previousDates, outcome }, 'A10', undefined, 'total')}>{value(before[outcome], before.reports)}</Link> :
            value(before[outcome], before.reports)}</td>
            <td>{delta == null ? '—' : `${delta > 0 ? '+' : ''}${delta.toLocaleString('vi-VN', { maximumFractionDigits: 1 })}`}</td></>}
        </tr>;
      })}</tbody>
    </table></div>
  </section>;
}

function SeverityDetails() {
  const { q } = useExplore();
  const [open, setOpen] = useState(false);
  if (!q) return null;
  return <details className="card surveillance-section" onToggle={(event) => setOpen(event.currentTarget.open)}>
    <summary>Mức độ nghiêm trọng và hồi phục trong kỳ</summary>
    {open && <SeverityProfile key={JSON.stringify(q)} q={q} />}
  </details>;
}

function SeverityProfile({ q }: { q: PageQuery }) {
  const result = useExploreApi((query) => apiGet('/surveillance/clinical-profile', { query }), 'analysis:severity');
  if (result.loading) return <p role="status">Đang tải kết cục và hồi phục…</p>;
  if (result.error) return <p role="alert" className="error">{result.error}</p>;
  const data = result.data?.data;
  return data && <CohortProfile data={data} query={q} reportLink={(patch) => reports(q, patch, 'A10')} showCompleteness={false} />;
}

export function SurveillanceAnalysis() {
  const { q, params, setParam } = useExplore();
  const item = activeQuestion(params);
  const allOutcomes = params.get('outcome_level') === 'total';
  const crossLink = (workflow: 'A11' | 'A12' | 'UC8', group?: 'manufacturer') => {
    const next = new URLSearchParams(params);
    next.set('eda', workflow);
    if (group) next.set('eda_group', group);
    return { search: next.toString() };
  };

  return <section aria-label="Phân tích giám sát">
    <label className="doctor-field surveillance-question">
      <span>Nội dung phân tích</span>
      <select aria-label="Nội dung phân tích" value={item.id} onChange={(e) => setParam('eda', e.target.value)}>
        {QUESTIONS.map((group) => <optgroup key={group.label} label={group.label}>
          {group.items.map((question) => <option key={question.id} value={question.id}>{question.label}</option>)}
        </optgroup>)}
      </select>
    </label>
    {item.id === 'A10' && <label className="eda-selector">Phạm vi kết cục
      <select aria-label="Phạm vi kết cục" value={allOutcomes ? 'total' : 'symptom'}
        onChange={(e) => setParam('outcome_level', e.target.value === 'total' ? 'total' : undefined)}>
        <option value="symptom">Theo biến cố</option>
        <option value="total">Toàn nhóm đang lọc</option>
      </select>
    </label>}
    {item.id === 'A10' && <p><Link to={crossLink('UC8')}>Xem các yếu tố liên quan đến kết cục nghiêm trọng</Link></p>}
    {item.id === 'A7' && <p><Link to={crossLink('A12', 'manufacturer')}>Xem tỷ trọng biến cố theo hãng</Link></p>}
    {item.id === 'A5' && <p><Link to={crossLink('A11')}>Xem các cặp triệu chứng</Link></p>}
    <ErrorBoundary key={item.id} title={item.label}>
      {item.id === 'UC8' ? q && <UC8Outcomes key={JSON.stringify(q)} query={q} /> :
        item.id === 'A10' && allOutcomes ? q && <OutcomeTotals key={JSON.stringify(q)} /> :
        isExtraWorkflow(item.id) ? <ExtraEdaTab workflow={item.id} surveillance /> :
        <EdaTab workflow={item.id} surveillance />}
      {item.id === 'A10' && <SeverityDetails />}
      {item.id === 'A12' && <ExtraGroups />}
    </ErrorBoundary>
  </section>;
}
