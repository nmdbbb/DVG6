import { useState, type ReactNode } from 'react';
import { Link } from 'react-router-dom';
import { apiGet } from '../../api/client';
import type { components, paths } from '../../api/schema';
import { fmtNumber, fmtInt } from '../../lib/format';
import { DIM_LABEL, fmtPctPts, fmtRange, OUTCOME_LABEL, valueLabel } from '../../lib/exploreLabels';
import type { SharedQuery } from '../../lib/exploreFilters';
import { symptomLabel } from '../../lib/symptom_vi';
import { Chart, axisStyle } from '../Chart';
import { DataCompleteness } from '../doctor/SurveillanceAnalytics';
import { EdaBars } from './EdaBars';
import { CooccurrenceCard } from './CooccurrenceCard';
import { type PageQuery, useExplore, useExploreApi } from './context';
import { OnsetCard } from './OnsetCard';
import { OutcomesCard } from './OutcomesCard';
import { StatCards } from './StatCards';
import { TrendCard } from './TrendCard';

type Schemas = components['schemas'];
type Row = Schemas['EdaMeasure'];
type Section = Schemas['EdaSection'];
type Result = Schemas['EdaComparison'];
export type Workflow = paths['/explore/eda-comparison/{workflow}']['get']['parameters']['path']['workflow'];
type Group = NonNullable<NonNullable<paths['/explore/eda-comparison/{workflow}']['get']['parameters']['query']>['group']>;
type Patch = Partial<SharedQuery> & { co_symptom?: string; onset_band?: string };

const GROUPS: Group[] = ['age_group', 'sex', 'manufacturer', 'product', 'dose_series', 'report_year'];
const MFR = ['PFIZER-BIONTECH', 'MODERNA', 'JANSSEN'] as const;
const EPSILON = 0.12;
export const EDA_TABS: { id: Workflow; title: string }[] = [
  { id: 'A0', title: 'Tổng quan' },
  { id: 'A1', title: 'Tần suất' },
  { id: 'A9', title: 'Khởi phát' },
  { id: 'A10', title: 'Kết cục' },
  { id: 'A11', title: 'Đồng báo cáo' },
  { id: 'A12', title: 'Theo nhóm' },
];

function rate(n: number, total: number) {
  return total ? 100 * n / total : null;
}

function shown(key: string, workflow: Workflow, group: string) {
  if (workflow === 'A0') return compositionLabel(group, key);
  if (workflow === 'A12') return valueLabel(group, key);
  if (workflow === 'A9') return `${key} ngày`;
  if (workflow === 'A10') return OUTCOME_LABEL[key as keyof typeof OUTCOME_LABEL] ?? key;
  if (workflow === 'A11') return key.split(' × ').map(symptomLabel).join(' × ');
  return symptomLabel(key);
}

function signed(n: number | null, unit = '') {
  return n == null ? '—' : `${n > 0 ? '+' : ''}${fmtNumber(Number(n.toFixed(2)))}${unit}`;
}
function change(row: Row, counts: boolean) {
  if (counts) return row.current - row.previous;
  const a = rate(row.current, row.current_total), b = rate(row.previous, row.previous_total);
  return a == null || b == null ? null : a - b;
}
function rateLabel(n: number, total: number) {
  return total ? `${fmtInt(n)} / ${fmtInt(total)} · ${fmtPctPts(100 * n / total, 2)}` : '—';
}
function compareLabel(period: Result['previous']) {
  return period?.start && period.end ? fmtRange(period.start, period.end) : '—';
}
function reportLink(q: PageQuery, period: Result['previous'], patch: Patch, workflow: Workflow, group?: Group) {
  const params = new URLSearchParams({ view: 'reports', report_origin: 'analysis', eda: workflow });
  if (group) params.set('eda_group', group);
  for (const [key, value] of Object.entries({ ...q, recv_from: period?.start, recv_to: period?.end, ...patch })) {
    if (value) params.set(key, value);
  }
  return { pathname: '/doctor', search: params.toString() };
}

function drillPatch(workflow: Workflow, section: Section, row: Row, group: Group, q: PageQuery): Patch | undefined {
  if (workflow === 'A1') return { symptom: row.key };
  if (workflow === 'A9') return { symptom: section.key, onset_band: row.key.replace('–', '-') };
  if (workflow === 'A10') return { symptom: section.key, outcome: row.key as SharedQuery['outcome'] };
  if (workflow === 'A11' && row.pair) return { symptom: row.pair[0], co_symptom: row.pair[1] };
  if (workflow === 'A12' && !(group === 'product' && q.exclude_product) && group !== 'report_year' && row.key !== '(Other)') {
    return { symptom: section.key, [group]: row.key };
  }
  return undefined;
}

function PairsChart({ title, labels, current, previous, unit = '%' }: {
  title: string; labels: string[]; current: (number | null)[]; previous: (number | null)[]; unit?: string;
}) {
  return <Chart ariaLabel={title} height={255} option={(t) => ({
    color: [t.series1, t.series2],
    grid: { left: 48, right: 14, top: 40, bottom: 40 },
    legend: { top: 0, textStyle: { color: t.textSecondary } },
    tooltip: { trigger: 'axis', valueFormatter: (value: unknown) => typeof value === 'number' ? `${fmtNumber(Number(value.toFixed(2)))}${unit}` : '—' },
    xAxis: { type: 'category', data: labels, ...axisStyle(t) },
    yAxis: { type: 'value', name: unit || 'Số nhóm', ...axisStyle(t) },
    series: [
      { name: 'Kỳ trước', type: 'bar', data: previous, barMaxWidth: 30 },
      { name: 'Kỳ đang xem', type: 'bar', data: current, barMaxWidth: 30 },
    ],
  })} />;
}

function DivergingBars({ rows, workflow, group }: { rows: Row[]; workflow: Workflow; group: string }) {
  const counts = workflow === 'A1';
  const top = [...rows].filter((row) => change(row, counts) != null)
    .sort((a, b) => Math.abs(change(b, counts) ?? 0) - Math.abs(change(a, counts) ?? 0)).slice(0, 12).reverse();
  if (!top.length) return null;
  const labels = top.map((row) => shown(row.key, workflow, group));
  return <Chart ariaLabel="Biểu đồ tăng giảm giữa hai kỳ" height={Math.max(218, top.length * 28 + 55)} option={(t) => ({
    grid: { left: 10, right: 26, top: 9, bottom: 48, containLabel: true },
    tooltip: { trigger: 'axis', confine: true, valueFormatter: (n: unknown) => typeof n === 'number' ? signed(n, counts ? ' báo cáo' : ' điểm %') : '—' },
    xAxis: { type: 'value', name: counts ? 'Báo cáo' : 'Điểm %', nameLocation: 'middle', nameGap: 28, ...axisStyle(t) },
    yAxis: { type: 'category', data: labels, ...axisStyle(t), axisLabel: { color: t.muted, width: 190, overflow: 'truncate' } },
    series: [{ type: 'bar', barMaxWidth: 21, data: top.map((r) => {
      const value = change(r, counts) ?? 0;
      return { value, itemStyle: { color: value >= 0 ? t.series1 : t.series2 } };
    }) }],
  })} />;
}

function CohortHistogram({ rows }: { rows: Row[] }) {
  const ranges = Array.from({ length: 10 }, (_, i) => `${10 * i}–${10 * (i + 1)}%`);
  const bins = (period: 'current' | 'previous') => {
    const counts = ranges.map(() => 0);
    for (const row of rows) {
      const ratio = rate(row[period], row[`${period}_total`]);
      if (ratio != null) counts[Math.min(9, Math.floor(ratio / 10))] += 1;
    }
    return counts;
  };
  return <PairsChart title="Phân bố tỷ trọng giữa các nhóm" labels={ranges} current={bins('current')} previous={bins('previous')} unit="" />;
}

function OutcomeDistribution({ rows }: { rows: Row[] }) {
  const [key, setKey] = useState(rows[0]?.key);
  const row = rows.find((r) => r.key === key);
  const distribution = (n?: number, total?: number) => {
    const value = n != null && total ? rate(n, total) : null;
    return value == null ? [null, null] : [100 - value, value];
  };
  return <>
    <label className="eda-selector">Kết cục xem trong biểu đồ
      <select aria-label="Kết cục xem trong biểu đồ" value={key} onChange={(e) => setKey(e.target.value)}>
        {rows.map((r) => <option key={r.key} value={r.key}>{shown(r.key, 'A10', '')}</option>)}
      </select>
    </label>
    <PairsChart title="Phân bố có cờ kết cục theo từng kỳ" labels={['Không có cờ Y', 'Có cờ Y']}
      current={distribution(row?.current, row?.current_total)} previous={distribution(row?.previous, row?.previous_total)} />
  </>;
}

function FrequencyCurrent({ data, q, totalOnly }: { data: Result; q: PageQuery; totalOnly: boolean }) {
  const rows = data.sections[0]?.rows ?? [];
  if (!rows.length) return <p>Không có biến cố trong kỳ đang xem.</p>;
  const values = new Map(data.split.map((r) => [JSON.stringify([r.symptom, r.manufacturer]), r.reports]));
  return <div className="card eda-card">
    <h3>{totalOnly ? 'Biến cố được báo cáo' : 'Số báo cáo theo biến cố và hãng'}</h3>
    {totalOnly ? <EdaBars title="Số báo cáo theo biến cố trong kỳ đang xem"
      rows={rows.map((row) => ({ label: symptomLabel(row.key), value: row.current }))}
      unit="count" axisName="Số báo cáo" /> : <><p className="muted">Mỗi đoạn cột đếm mã báo cáo duy nhất của hãng. Một báo cáo có thể được ghi ở nhiều hãng. Cột tổng trong bảng đếm mỗi mã báo cáo một lần.</p>
    <Chart ariaLabel="Biểu đồ số báo cáo theo hãng" height={Math.max(230, rows.length * 28 + 55)} option={(t) => ({
      color: [t.series1, t.series2, t.series3],
      grid: { left: 8, right: 20, top: 36, bottom: 18, containLabel: true },
      legend: { top: 0, textStyle: { color: t.textSecondary } },
      tooltip: { trigger: 'axis', confine: true },
      xAxis: { type: 'value', ...axisStyle(t) },
      yAxis: { type: 'category', inverse: true, data: rows.map((r) => symptomLabel(r.key)), ...axisStyle(t) },
      series: MFR.map((m) => ({
        type: 'bar', stack: 'manufacturer', name: m, barMaxWidth: 20,
        data: rows.map((r) => values.get(JSON.stringify([r.key, m])) ?? 0),
      })),
    })} /></>}
    <div className="eda-table"><table>
      <thead><tr><th>Biến cố</th><th>Tổng báo cáo</th>{!totalOnly && MFR.map((m) => <th key={m}>{m}</th>)}</tr></thead>
      <tbody>{rows.map((row) => <tr key={row.key}><th scope="row">{symptomLabel(row.key)}</th>
        <td><Link to={reportLink(q, data.current, { symptom: row.key }, 'A1')}>{fmtInt(row.current)}</Link></td>
        {!totalOnly && MFR.map((m) => <td key={m}>{fmtInt(values.get(JSON.stringify([row.key, m])) ?? 0)}</td>)}</tr>)}</tbody>
    </table></div>
  </div>;
}

function CurrentGroups({ data, group, q, focus, onFocus }: {
  data: Result; group: Group; q: PageQuery; focus?: string; onFocus: (key: string) => void;
}) {
  const headers = data.sections[0]?.rows.filter((r) => r.current_total).map((r) => r.key) ?? [];
  if (!headers.length) return <p>Không có nhóm báo cáo trong kỳ này.</p>;
  const selected = data.sections.find((section) => section.key === focus) ?? data.sections[0];
  const bars = selected.rows.filter((row) => row.current_total > 0).flatMap((row) => {
    const value = rate(row.current, row.current_total);
    return value == null ? [] : [{ label: valueLabel(group, row.key), value,
      detail: `${fmtInt(row.current)} / ${fmtInt(row.current_total)} báo cáo` }];
  }).sort((a, b) => b.value - a.value);
  return <div className="card eda-card">
    <h3>Tỷ trọng biến cố theo {DIM_LABEL[group]}</h3>
    <p className="muted">Mỗi ô đếm báo cáo có biến cố trên tổng báo cáo của nhóm. Độ đậm thể hiện tỷ trọng. Một báo cáo có thể thuộc nhiều nhóm sản phẩm, hãng hoặc mũi. Các nhóm ngoài 10 nhóm có nhiều báo cáo nhất được gộp vào nhóm Khác.</p>
    {data.sections.length > 1 && <label className="eda-selector">Biến cố trên biểu đồ
      <select aria-label="Biến cố trên biểu đồ" value={selected.key} onChange={(e) => onFocus(e.target.value)}>
        {data.sections.map((section) => <option key={section.key} value={section.key}>{symptomLabel(section.key)}</option>)}
      </select>
    </label>}
    <EdaBars title={`Tỷ trọng ${symptomLabel(selected.key)} theo ${DIM_LABEL[group]} trong kỳ đang xem`}
      rows={bars} unit="percentage" axisName="Tỷ trọng trong nhóm" />
    <div className="eda-table"><table>
      <thead><tr><th>Biến cố</th>{headers.map((h) => <th key={h}>{valueLabel(group, h)}</th>)}</tr></thead>
      <tbody>{data.sections.map((section) => <tr key={section.key}><th scope="row">{symptomLabel(section.key)}</th>
        {headers.map((h) => {
          const row = section.rows.find((r) => r.key === h);
          if (!row) return <td key={h}>—</td>;
          const patch = drillPatch('A12', section, row, group, q);
          return <td key={h} style={{ backgroundColor: `color-mix(in srgb, var(--accent) ${0.5 * (rate(row.current, row.current_total) ?? 0)}%, transparent)` }}>
            {patch ? <Link to={reportLink(q, data.current, patch, 'A12', group)}>{rateLabel(row.current, row.current_total)}</Link> : rateLabel(row.current, row.current_total)}
          </td>;
        })}
      </tr>)}</tbody>
    </table></div>
  </div>;
}

const groupOrder = new Intl.Collator('vi', { numeric: true });

function compositionLabel(group: string, key: string) {
  if (group === 'manufacturer' && key === 'MULTIPLE') return 'Nhiều hãng';
  if (group === 'manufacturer' && key === 'OTHER') return 'Hãng khác';
  return valueLabel(group, key);
}

function Composition({ section }: { section: Section }) {
  const title = `Cơ cấu theo ${DIM_LABEL[section.key]}`;
  const rows = section.rows.filter((row) => row.current > 0).sort((a, b) => section.key === 'age_group' ?
    groupOrder.compare(a.key, b.key) : b.current - a.current);
  return <div className="card eda-card">
    <h3>{title}</h3>
    <EdaBars title={`${title} trong kỳ đang xem`} rows={rows.map((row) => ({
      label: compositionLabel(section.key, row.key),
      axisLabel: row.key === 'PFIZER-BIONTECH' ? 'Pfizer' : row.key.startsWith('UNKNOWN') ? 'Không rõ' : undefined,
      value: 100 * row.current / row.current_total,
      detail: `${fmtInt(row.current)} / ${fmtInt(row.current_total)} báo cáo`,
    }))} unit="percentage" axisName="Tỷ trọng" max={100} compact />
    {rows.length ? <details className="eda-details">
      <summary>Xem bảng số liệu</summary>
      <div className="eda-table"><table aria-label={title}>
        <caption>Mẫu số {fmtInt(rows[0].current_total)} báo cáo</caption>
        <thead><tr><th scope="col">Nhóm</th><th scope="col">Số báo cáo</th><th scope="col">Tỷ trọng</th></tr></thead>
        <tbody>{rows.map((row) => (
          <tr key={row.key}><th scope="row">{compositionLabel(section.key, row.key)}</th>
            <td>{fmtInt(row.current)}</td>
            <td>{fmtPctPts(rate(row.current, row.current_total), 2)}</td></tr>
        ))}</tbody>
      </table></div>
    </details> : <p>Không có báo cáo trong kỳ.</p>}
  </div>;
}

function CompareOne({ workflow, group, data, section, q }: { workflow: Workflow; group: Group; data: Result; section: Section; q: PageQuery }) {
  const { rows } = section;
  const counts = workflow === 'A1';
  const minN = workflow === 'A12' ? 100 : 200;
  const baseN = workflow === 'A12' ? data.previous_reports ?? 0 : rows[0]?.previous_total ?? 0;
  const currentN = workflow === 'A12' ? data.current_reports : rows[0]?.current_total ?? 0;
  const sufficient = Math.min(baseN, currentN) >= minN;
  const focus = workflow === 'A0' ? section.key : group;
  const level = sufficient && section.psi != null ? (
    section.psi > EPSILON ? 'Vượt ngưỡng PSI thử nghiệm' : 'Trong ngưỡng PSI thử nghiệm'
  ) : 'Chưa đủ dữ liệu để đánh giá PSI';
  const renderValue = (row: Row, previous: boolean) => {
    const n = previous ? row.previous : row.current;
    const total = previous ? row.previous_total : row.current_total;
    const patch = drillPatch(workflow, section, row, group, q);
    const value = rateLabel(n, total);
    return patch && total && (!q.outcome || workflow !== 'A10' || q.outcome === patch.outcome)
      ? <Link to={reportLink(q, previous ? data.previous : data.current, patch, workflow, workflow === 'A12' ? group : undefined)}>{value}</Link> : value;
  };

  return <div className="card eda-card">
    {workflow === 'A0' && <h3>{DIM_LABEL[section.key]}</h3>}
    {['A0', 'A9', 'A12'].includes(workflow) && <p className="muted">
      {level}{workflow !== 'A0' && sufficient && section.psi != null ? ` · PSI ${fmtNumber(Number(section.psi.toFixed(3)))}` : ''}
    </p>}
    {workflow === 'A9' ? <PairsChart title="Phân bố ngày khởi phát theo hai kỳ"
      labels={rows.map((r) => shown(r.key, 'A9', group))}
      current={rows.map((r) => rate(r.current, r.current_total))}
      previous={rows.map((r) => rate(r.previous, r.previous_total))} /> :
      workflow === 'A10' ? <OutcomeDistribution rows={rows} /> :
      workflow === 'A12' ? <CohortHistogram rows={rows} /> :
      <DivergingBars rows={rows} workflow={workflow} group={focus} />}
    {rows.length ? <div className="eda-table"><table>
      <thead><tr><th>Nhóm đo</th><th>Kỳ đang xem</th><th>Kỳ trước</th>
        <th>{counts ? 'Chênh lệch báo cáo' : 'Chênh lệch điểm %'}</th>
        {['A1','A10','A11'].includes(workflow) && <th>PSI thử nghiệm</th>}</tr></thead>
      <tbody>{rows.map((row) => (
        <tr key={row.key}><th scope="row">{row.pair ? row.pair.map(symptomLabel).join(' × ') : shown(row.key, workflow, focus)}</th>
          <td>{renderValue(row, false)}</td><td>{renderValue(row, true)}</td>
          <td>{signed(change(row, counts))}</td>
          {['A1','A10','A11'].includes(workflow) && <td>
            {!sufficient || row.psi == null ? 'Chưa đủ mẫu' : `${fmtNumber(Number(row.psi.toFixed(3)))} · ${row.psi > EPSILON ? 'Vượt ngưỡng' : 'Trong ngưỡng'}`}
          </td>}
        </tr>
      ))}</tbody>
    </table></div> : <p>Không có nhóm báo cáo đủ dữ liệu.</p>}
  </div>;
}

const METHOD: Record<Workflow, string> = {
  A0: 'So tỷ trọng từng nhóm tuổi, giới và hãng giữa hai kỳ. Báo cáo ghi nhiều hãng nằm trong nhóm MULTIPLE.',
  A1: 'So số báo cáo duy nhất có từng biến cố. Thanh biểu đồ là kỳ đang xem trừ kỳ trước. Bảng kèm mẫu số báo cáo của mỗi kỳ.',
  A9: 'Hai kỳ dùng cùng khoảng ngày khởi phát. Mẫu số chỉ gồm báo cáo có biến cố đang xem và mốc hợp lệ. Mốc ở cấp báo cáo.',
  A10: 'So tỷ trọng có cờ kết cục trong số báo cáo chứa cùng biến cố. Nhóm không có cờ Y có thể gồm trường bị thiếu.',
  A11: 'So tỷ trọng báo cáo chứa cả hai triệu chứng trên toàn bộ báo cáo của từng kỳ. Hai kỳ giữ cùng danh sách cặp. Biểu đồ lấy tối đa 12 cặp thay đổi nhiều nhất.',
  A12: 'Biểu đồ đếm số nhóm rơi vào mỗi khoảng tỷ trọng. Xem tên và mẫu số từng nhóm trong bảng. PSI so hồ sơ tỷ trọng đã chuẩn hóa.',
};

function Comparison({ workflow, data, group, q, focus, onFocus }: {
  workflow: Workflow; data: Result; group: Group; q: PageQuery; focus?: string; onFocus?: (key: string) => void;
}) {
  const [key, setKey] = useState(data.sections[0]?.key);
  if (!data.previous) return <p className="card eda-card">Kho chưa bao phủ đủ kỳ liền trước để so sánh khoảng ngày này.</p>;
  if (!data.sections.length) return <p className="card eda-card">Không có nhóm báo cáo đủ dữ liệu.</p>;
  const multiple = ['A9', 'A10', 'A12'].includes(workflow) && data.sections.length > 1;
  const sections = multiple ? [data.sections.find((s) => s.key === (focus ?? key)) ?? data.sections[0]] : data.sections;
  return <>
    <p className="muted">Kỳ đang xem {compareLabel(data.current)} · Kỳ đối chiếu {compareLabel(data.previous)}. {METHOD[workflow]}</p>
    {workflow === 'A0' && <p>
      {fmtInt(data.current_reports)} báo cáo ở kỳ đang xem và {fmtInt(data.previous_reports)} báo cáo ở kỳ trước
      {' '}({signed(data.current_reports - (data.previous_reports ?? 0), ' báo cáo')}).
    </p>}
    <p className="muted">Ngưỡng PSI minh họa {fmtNumber(EPSILON)}, tối thiểu {workflow === 'A12' ? 100 : 200} báo cáo mỗi kỳ theo mẫu số của phép đo.</p>
    {multiple && <label className="eda-selector">Biến cố đối chiếu
      <select aria-label="Biến cố đối chiếu" value={sections[0]?.key} onChange={(e) => (onFocus ?? setKey)(e.target.value)}>
        {data.sections.map((s) => <option key={s.key} value={s.key}>{symptomLabel(s.key)}</option>)}
      </select>
    </label>}
    {sections.map((section) => <CompareOne key={section.key} workflow={workflow} data={data} section={section} group={group} q={q} />)}
  </>;
}

function CurrentCompleteness() {
  const profile = useExploreApi((q) => apiGet('/surveillance/clinical-profile', { query: q }), 'eda:completeness');
  if (profile.loading) return <p role="status">Đang tải độ đầy đủ dữ liệu…</p>;
  if (profile.error) return <p role="alert" className="error">Không tải được độ đầy đủ dữ liệu. {profile.error}</p>;
  return profile.data && <DataCompleteness data={profile.data.data} className="card eda-card" heading="h3" />;
}

export function EdaTab({ workflow, surveillance = false }: { workflow: Workflow; surveillance?: boolean }) {
  const ctx = useExplore();
  const group = GROUPS.find((g) => g === ctx.params.get('eda_group')) ?? 'age_group';
  const symptom = workflow === 'A9' ? ctx.params.get('a9s') || ctx.applied.symptom : ctx.applied.symptom;
  const response = useExploreApi((q) => apiGet('/explore/eda-comparison/{workflow}', {
    path: { workflow }, query: { ...q, symptom, group },
  }), `eda:${workflow}:${group}:${symptom ?? ''}`);
  const data = !response.loading ? response.data?.data : undefined;
  const q = ctx.q;
  const focus = ctx.params.get('a12s') ?? undefined;
  const onFocus = (key: string) => ctx.setParam('a12s', key);
  let current: ReactNode;
  switch (workflow) {
    case 'A0': current = <>{!surveillance && <><StatCards currentOnly /><TrendCard currentOnly /></>}<CurrentCompleteness />
      {data && <div className="eda-composition">{data.sections.map((s) => <Composition section={s} key={s.key} />)}</div>}</>; break;
    case 'A1': current = data && q && <FrequencyCurrent data={data} q={q} totalOnly={surveillance} />; break;
    case 'A9': current = <OnsetCard />; break;
    case 'A10': current = <OutcomesCard />; break;
    case 'A11': current = <CooccurrenceCard surveillance={surveillance} />; break;
    case 'A12': current = data && q && <CurrentGroups data={data} group={group} q={q} focus={focus} onFocus={onFocus} />; break;
  }
  return (
    <div className="eda-workflow">
      {workflow === 'A12' && <label className="eda-selector">Phân nhóm
        <select aria-label="Phân nhóm" value={group} onChange={(e) => ctx.setParam('eda_group', e.target.value)}>
          {GROUPS.map((g) => <option key={g} value={g}>{DIM_LABEL[g]}</option>)}
        </select>
      </label>}
      <section aria-labelledby="eda-current">
        <h2 id="eda-current">Phân tích kỳ đang xem</h2>
        {current ?? ((workflow === 'A1' || workflow === 'A12') &&
          (response.error ? <p role="alert" className="error">{response.error}</p>
            : !ctx.noData && <p role="status">Đang tải số liệu kỳ đang xem…</p>))}
      </section>
      <section aria-labelledby="eda-previous"><h2 id="eda-previous">So sánh với kỳ liền trước</h2>
        {response.error ? <p role="alert" className="error">{response.error}</p>
          : data && q ? <Comparison key={JSON.stringify([q,group,symptom])} data={data} q={q} workflow={workflow} group={group}
            focus={workflow === 'A12' ? focus : undefined} onFocus={workflow === 'A12' ? onFocus : undefined} />
          : !ctx.noData && <p role="status">Đang tải đối chiếu…</p>}
      </section>
    </div>
  );
}
