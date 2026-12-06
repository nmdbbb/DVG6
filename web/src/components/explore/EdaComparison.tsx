import { useState, type ReactNode } from 'react';
import { Link } from 'react-router-dom';
import { apiGet } from '../../api/client';
import type { components, paths } from '../../api/schema';
import { fmtInt } from '../../lib/format';
import { DIM_LABEL, fmtPctPts, fmtRange, OUTCOME_LABEL, valueLabel } from '../../lib/exploreLabels';
import type { SharedQuery } from '../../lib/exploreFilters';
import { symptomDisplayName, symptomLabel } from '../../lib/symptom_vi';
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
export type Group = NonNullable<NonNullable<paths['/explore/eda-comparison/{workflow}']['get']['parameters']['query']>['group']>;
type Patch = Partial<SharedQuery> & { co_symptom?: string; onset_band?: string };

export const GROUPS: Group[] = ['age_group', 'sex', 'manufacturer', 'product', 'dose_series', 'report_year'];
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

export function rate(n: number, total: number) {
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
  if (n == null) return '—';
  const rounded = Number(n.toFixed(2));
  return `${rounded > 0 ? '+' : ''}${fmtInt(rounded)}${unit}`;
}
function change(row: Row, counts: boolean) {
  if (counts) return row.current - row.previous;
  const a = rate(row.current, row.current_total), b = rate(row.previous, row.previous_total);
  return a == null || b == null ? null : a - b;
}
function ReportValue({ n, total, counts = false }: { n: number; total: number; counts?: boolean }) {
  if (counts) return <span className="eda-value"><strong>{fmtInt(n)}</strong></span>;
  if (!total) return <span className="muted" aria-label="Chưa có mẫu số">—</span>;
  return <span className="eda-value">
    <strong>{fmtPctPts(rate(n, total), 2)}</strong><small>{fmtInt(n)} / {fmtInt(total)}</small>
  </span>;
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

export function PairsChart({ title, labels, current, previous, unit = '%', horizontal = false }: {
  title: string; labels: string[]; current: (number | null)[]; previous: (number | null)[]; unit?: string; horizontal?: boolean;
}) {
  return <Chart ariaLabel={title} height={horizontal ? Math.max(240, 38 * labels.length + 74) : 255} option={(t) => {
    const valueAxis = { type: 'value', name: unit || 'Số nhóm', ...axisStyle(t),
      axisLabel: { color: t.muted, fontSize: 11, formatter: (v: number) => unit ? `${fmtInt(v)}${unit}` : fmtInt(v) } };
    const categoryAxis = { type: 'category', data: labels, ...axisStyle(t), inverse: horizontal };
    return {
      color: [t.axis, t.series1],
      grid: { left: 8, right: 28, top: 42, bottom: 34, containLabel: true },
      legend: { top: 0, left: 0, textStyle: { color: t.textSecondary } },
      tooltip: { trigger: 'axis', confine: true, valueFormatter: (value: unknown) => typeof value === 'number' ? `${fmtInt(Number(value.toFixed(2)))}${unit}` : '—' },
      xAxis: horizontal ? valueAxis : categoryAxis,
      yAxis: horizontal ? categoryAxis : valueAxis,
      series: [
        { name: 'Kỳ trước', type: 'bar', data: previous, barMaxWidth: 18 },
        { name: 'Kỳ đang xem', type: 'bar', data: current, barMaxWidth: 18 },
      ],
    };
  }} />;
}

function DivergingBars({ rows, workflow, group }: { rows: Row[]; workflow: Workflow; group: string }) {
  const counts = workflow === 'A1';
  const top = [...rows].filter((row) => change(row, counts) != null)
    .sort((a, b) => Math.abs(change(b, counts) ?? 0) - Math.abs(change(a, counts) ?? 0)).slice(0, 12).reverse();
  if (!top.length) return null;
  const label = (row: Row) => workflow === 'A1' ? symptomDisplayName(row.key) :
    row.pair ? row.pair.map(symptomDisplayName).join(' × ') : shown(row.key, workflow, group);
  return <Chart ariaLabel={counts ? 'Thay đổi số báo cáo' : 'Thay đổi tỷ trọng báo cáo'}
    height={Math.max(188, top.length * 29 + 58)} option={(t) => ({
    animation: false,
    grid: { left: 8, right: 22, top: 4, bottom: 44, containLabel: true },
    tooltip: { trigger: 'axis', confine: true, valueFormatter: (n: unknown) => typeof n === 'number' ? signed(n, counts ? ' báo cáo' : ' điểm %') : '—' },
    xAxis: { type: 'value', name: counts ? 'Chênh lệch số báo cáo' : 'Chênh lệch điểm %', nameLocation: 'middle', nameGap: 28, ...axisStyle(t) },
    yAxis: { type: 'category', data: top.map(label), ...axisStyle(t), axisLabel: { color: t.textSecondary, width: 160, overflow: 'truncate' } },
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
  return <PairsChart title="Tỷ trọng từng kết cục trong hai kỳ" horizontal
    labels={rows.map((row) => shown(row.key, 'A10', ''))}
    current={rows.map((row) => rate(row.current, row.current_total))}
    previous={rows.map((row) => rate(row.previous, row.previous_total))} />;
}

function FrequencyCurrent({ data, q, totalOnly, compact = false }: { data: Result; q: PageQuery; totalOnly: boolean; compact?: boolean }) {
  const rows = data.sections[0]?.rows ?? [];
  if (!rows.length) return <p>Không có biến cố trong kỳ đang xem.</p>;
  const values = new Map(data.split.map((r) => [JSON.stringify([r.symptom, r.manufacturer]), r.reports]));
  return <div className="card eda-card">
    <h3>{totalOnly ? 'Biến cố được báo cáo' : 'Số báo cáo theo biến cố và hãng'}</h3>
    {totalOnly ? <EdaBars title="Số báo cáo theo biến cố trong kỳ đang xem"
      rows={rows.map((row) => ({ label: symptomDisplayName(row.key), value: row.current }))}
      unit="count" axisName="Số báo cáo" /> : <>{!compact && <p className="muted">Mỗi đoạn cột đếm mã báo cáo duy nhất của hãng. Một báo cáo có thể được ghi ở nhiều hãng. Cột tổng trong bảng đếm mỗi mã báo cáo một lần.</p>}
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
      <thead><tr><th>Biến cố</th><th className="eda-numeric">Số báo cáo</th>{!totalOnly && MFR.map((m) => <th key={m}>{m}</th>)}</tr></thead>
      <tbody>{rows.map((row) => <tr key={row.key}><th scope="row">{symptomLabel(row.key)}</th>
        <td className="eda-numeric"><Link to={reportLink(q, data.current, { symptom: row.key }, 'A1')}>{fmtInt(row.current)}</Link></td>
        {!totalOnly && MFR.map((m) => <td key={m}>{fmtInt(values.get(JSON.stringify([row.key, m])) ?? 0)}</td>)}</tr>)}</tbody>
    </table></div>
  </div>;
}

function CurrentGroups({ data, group, q, focus, onFocus, compact = false }: {
  data: Result; group: Group; q: PageQuery; focus?: string; onFocus: (key: string) => void; compact?: boolean;
}) {
  const selected = data.sections.find((section) => section.key === focus) ?? data.sections[0];
  const rows = selected?.rows.filter((row) => row.current_total > 0)
    .sort((a, b) => b.current / b.current_total - a.current / a.current_total) ?? [];
  if (!rows.length) return <p>Không có báo cáo theo nhóm trong kỳ này.</p>;
  const dimension = DIM_LABEL[group];
  const rowsByGroup = rows.map((row) => row.key);
  const link = (section: Section, row: Row, children: ReactNode) => {
    const patch = drillPatch('A12', section, row, group, q);
    return patch ? <Link to={reportLink(q, data.current, patch, 'A12', group)}
      aria-label={`Mở ${fmtInt(row.current)} báo cáo · ${symptomLabel(section.key)} · ${valueLabel(group, row.key)}`}>{children}</Link> : children;
  };

  return <div className="card eda-card">
    <h3>{symptomDisplayName(selected.key)} theo {dimension.toLocaleLowerCase('vi')}</h3>
    {!compact && <p className="muted chart-copy">Tỷ trọng tính trên tổng số báo cáo của từng nhóm.</p>}
    {data.sections.length > 1 && <label className="eda-selector">Biến cố
      <select aria-label="Biến cố trên biểu đồ" value={selected.key} onChange={(e) => onFocus(e.target.value)}>
        {data.sections.map((section) => <option key={section.key} value={section.key}>{symptomLabel(section.key)}</option>)}
      </select>
    </label>}
    <EdaBars title={`Tỷ trọng ${symptomDisplayName(selected.key)} theo ${dimension.toLocaleLowerCase('vi')}`}
      rows={rows.map((row) => ({ label: valueLabel(group, row.key), value: 100 * row.current / row.current_total,
        detail: `${fmtInt(row.current)} / ${fmtInt(row.current_total)} báo cáo` }))}
      unit="percentage" axisName="Tỷ trọng trong nhóm" digits={2} />
    <div className="eda-table"><table aria-label={`Số liệu theo ${dimension.toLocaleLowerCase('vi')}`}>
      {data.sections.length === 1 ? <>
        <thead><tr><th scope="col">{dimension}</th><th scope="col" className="eda-numeric">Có biến cố / Tổng</th>
          <th scope="col" className="eda-numeric">Tỷ trọng</th></tr></thead>
        <tbody>{rows.map((row) => <tr key={row.key}><th scope="row">{valueLabel(group, row.key)}</th>
          <td className="eda-numeric">{link(selected, row, `${fmtInt(row.current)} / ${fmtInt(row.current_total)}`)}</td>
          <td className="eda-numeric"><strong>{fmtPctPts(rate(row.current, row.current_total), 2)}</strong></td>
        </tr>)}</tbody>
      </> : <>
        <thead><tr><th scope="col">Biến cố</th>
          {rowsByGroup.map((key) => <th scope="col" className="eda-numeric" key={key}>{valueLabel(group, key)}</th>)}</tr></thead>
        <tbody>{data.sections.map((section) => <tr key={section.key}><th scope="row">{symptomDisplayName(section.key)}</th>
          {rowsByGroup.map((key) => {
            const row = section.rows.find((item) => item.key === key);
            return <td key={key} className="eda-numeric" style={{ backgroundColor: `color-mix(in srgb, var(--accent) ${0.5 * (row ? rate(row.current, row.current_total) ?? 0 : 0)}%, transparent)` }}>
              {row ? link(section, row, <ReportValue n={row.current} total={row.current_total} />) : '—'}
            </td>;
          })}
        </tr>)}</tbody>
      </>}
    </table></div>
  </div>;
}

export const groupOrder = new Intl.Collator('vi', { numeric: true });

export function compositionLabel(group: string, key: string) {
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

/** Cỡ mẫu của một phép đo PSI và ngưỡng tối thiểu (thử nghiệm, chưa hiệu chỉnh). */
function sampleSize(workflow: Workflow, data: Result, section: Section) {
  const minN = workflow === 'A12' ? 100 : 200;
  const baseN = workflow === 'A12' ? data.previous_reports ?? 0 : section.rows[0]?.previous_total ?? 0;
  const currentN = workflow === 'A12' ? data.current_reports : section.rows[0]?.current_total ?? 0;
  return { minN, baseN, currentN, sufficient: Math.min(baseN, currentN) >= minN };
}

export type ShiftState = 'review' | 'ok' | 'insufficient' | 'unavailable';
export interface ShiftSummary {
  state: ShiftState;
  /** Phép đo vượt ngưỡng, đã gắn nhãn hiển thị. */
  flagged: string[];
  checked: number;
  baseN: number | null;
  currentN: number;
}

/** Gộp trạng thái PSI của mọi phép đo trong một workflow, cùng quy tắc với bảng "Chỉ số dịch chuyển". */
export function summarizeShift(workflow: Workflow, data: Result, group: Group, only?: string[]): ShiftSummary {
  if (only) data = { ...data, sections: data.sections.filter((s) => only.includes(s.key)) };
  const base = { flagged: [] as string[], checked: 0, baseN: data.previous_reports ?? null, currentN: data.current_reports };
  if (!data.previous || !data.sections.length) return { ...base, state: 'unavailable' };
  let anySufficient = false;
  for (const section of data.sections) {
    if (!sampleSize(workflow, data, section).sufficient) continue;
    anySufficient = true;
    const focus = workflow === 'A0' ? section.key : group;
    const sectionLabel = workflow === 'A0' ? DIM_LABEL[section.key] ?? 'Kết cục' : symptomDisplayName(section.key);
    const rowLabel = (row: Row) => row.pair ? row.pair.map(symptomDisplayName).join(' × ') : shown(row.key, workflow, focus);
    const multi = ['A9', 'A10', 'A12'].includes(workflow) && data.sections.length > 1;
    if (section.psi != null) {
      base.checked += 1;
      if (section.psi > EPSILON) base.flagged.push(sectionLabel);
    } else {
      for (const row of section.rows) {
        if (row.psi == null) continue;
        base.checked += 1;
        if (row.psi > EPSILON) base.flagged.push(multi ? `${sectionLabel}: ${rowLabel(row)}` : rowLabel(row));
      }
    }
  }
  if (!anySufficient) return { ...base, state: 'insufficient' };
  if (!base.checked) return { ...base, state: 'unavailable' };
  return { ...base, state: base.flagged.length ? 'review' : 'ok' };
}

function CompareOne({ workflow, group, data, section, q, compact = false }: {
  workflow: Workflow; group: Group; data: Result; section: Section; q: PageQuery; compact?: boolean;
}) {
  const { rows } = section;
  const counts = workflow === 'A1';
  const { minN, sufficient } = sampleSize(workflow, data, section);
  const focus = workflow === 'A0' ? section.key : group;
  const measureName = workflow === 'A0' || workflow === 'A12' ? DIM_LABEL[focus] : workflow === 'A9' ? 'Khởi phát' :
    workflow === 'A10' ? 'Kết cục' : workflow === 'A11' ? 'Cặp triệu chứng' : 'Biến cố';
  const rowLabel = (row: Row) => row.pair ? row.pair.map(symptomDisplayName).join(' × ') : shown(row.key, workflow, focus);
  const renderValue = (row: Row, previous: boolean) => {
    const n = previous ? row.previous : row.current;
    const total = previous ? row.previous_total : row.current_total;
    const patch = drillPatch(workflow, section, row, group, q);
    const value = <ReportValue n={n} total={total} counts={counts} />;
    return patch && total && (!q.outcome || workflow !== 'A10' || q.outcome === patch.outcome)
      ? <Link aria-label={`Mở ${fmtInt(n)} báo cáo kỳ ${previous ? 'trước' : 'đang xem'} · ${rowLabel(row)}`}
        to={reportLink(q, previous ? data.previous : data.current, patch, workflow, workflow === 'A12' ? group : undefined)}>{value}</Link> : value;
  };
  const psiRows = rows.filter((row) => row.psi != null);
  const sortedRows = workflow === 'A12' ?
    [...rows].sort((a, b) => Math.abs(change(b, false) ?? 0) - Math.abs(change(a, false) ?? 0)) : rows;

  return <div className="card eda-card">
    <h3>{workflow === 'A0' ? `Cơ cấu theo ${measureName.toLocaleLowerCase('vi')}` :
      workflow === 'A1' ? 'Biến cố tăng hoặc giảm' :
      workflow === 'A9' ? 'Phân bố ngày khởi phát' :
      workflow === 'A10' ? 'Tỷ trọng theo kết cục' :
      workflow === 'A11' ? 'Thay đổi theo cặp triệu chứng' : `Thay đổi theo ${measureName.toLocaleLowerCase('vi')}`}</h3>
    {workflow === 'A9' ? <PairsChart title="Phân bố ngày khởi phát theo hai kỳ"
      labels={rows.map((r) => shown(r.key, 'A9', group))}
      current={rows.map((r) => rate(r.current, r.current_total))}
      previous={rows.map((r) => rate(r.previous, r.previous_total))} /> :
      workflow === 'A10' ? <OutcomeDistribution rows={rows} /> :
      <DivergingBars rows={rows} workflow={workflow} group={focus} />}
    {rows.length ? <div className="eda-table"><table>
      <thead><tr><th scope="col">{measureName}</th>
        <th scope="col" className="eda-numeric">Kỳ đang xem</th><th scope="col" className="eda-numeric">Kỳ trước</th>
        <th scope="col" className="eda-numeric">{counts ? 'Chênh lệch (báo cáo)' : 'Chênh lệch (điểm %)'}</th></tr></thead>
      <tbody>{sortedRows.map((row) => {
        const delta = change(row, counts);
        return <tr key={row.key}><th scope="row">{rowLabel(row)}</th>
          <td className="eda-numeric">{renderValue(row, false)}</td>
          <td className="eda-numeric">{renderValue(row, true)}</td>
          <td className={`eda-numeric eda-delta ${delta != null && delta !== 0 ? delta > 0 ? 'eda-up' : 'eda-down' : ''}`}>{signed(delta)}</td>
        </tr>;
      })}</tbody>
    </table></div> : <p>Không có nhóm báo cáo đủ dữ liệu.</p>}
    {workflow === 'A12' && rows.length > 0 && <details className="eda-details eda-method">
      <summary>Phân bố tỷ trọng giữa các nhóm</summary><CohortHistogram rows={rows} />
    </details>}
    {!compact && <details className="eda-details eda-method">
      <summary>Chỉ số dịch chuyển (PSI)</summary>
      <p className="muted">Ngưỡng thử nghiệm {fmtInt(EPSILON)}. Cần tối thiểu {minN} báo cáo ở mỗi kỳ theo mẫu số dùng cho phép đo.</p>
      {!sufficient ? <p>Chưa đủ mẫu.</p> : (section.psi != null ?
        <p>PSI {fmtInt(Number(section.psi.toFixed(3)))} · {section.psi > EPSILON ? 'Vượt ngưỡng' : 'Trong ngưỡng'}</p> :
        psiRows.length ? <ul className="review-pairs">{psiRows.map((row) => (
          <li key={row.key}><span>{rowLabel(row)}</span><strong>{fmtInt(Number(row.psi!.toFixed(3)))} · {row.psi! > EPSILON ? 'Vượt ngưỡng' : 'Trong ngưỡng'}</strong></li>
        ))}</ul> : <p>Chưa tính được PSI cho phép đo này.</p>)}
    </details>}
  </div>;
}

const METHOD: Record<Workflow, string> = {
  A0: 'So cơ cấu tuổi, giới và hãng. Báo cáo ghi nhiều hãng nằm trong nhóm Nhiều hãng.',
  A1: 'Đếm báo cáo duy nhất cho mỗi biến cố. Chênh lệch bằng kỳ đang xem trừ kỳ trước.',
  A9: 'Hai kỳ dùng cùng khoảng ngày khởi phát. Mẫu số chỉ gồm báo cáo có biến cố đang xem và mốc hợp lệ. Mốc ở cấp báo cáo.',
  A10: 'So tỷ trọng có cờ kết cục trong số báo cáo chứa cùng biến cố. Nhóm không có cờ Y có thể gồm trường bị thiếu.',
  A11: 'So tỷ trọng báo cáo chứa cả hai triệu chứng trên toàn bộ báo cáo của từng kỳ. Hai kỳ giữ cùng danh sách cặp. Biểu đồ lấy tối đa 12 cặp thay đổi nhiều nhất.',
  A12: 'Mẫu số là tổng báo cáo trong từng nhóm. Một báo cáo có thể ghi nhiều hãng, sản phẩm hoặc mũi. Các nhóm ngoài 10 nhóm lớn nhất được gộp vào Khác.',
};

function Comparison({ workflow, data, group, q, focus, onFocus, compact = false }: {
  workflow: Workflow; data: Result; group: Group; q: PageQuery; focus?: string; onFocus?: (key: string) => void; compact?: boolean;
}) {
  const [key, setKey] = useState(data.sections[0]?.key);
  if (!data.previous) return <p className="card eda-card">Kho chưa bao phủ đủ kỳ liền trước để so sánh khoảng ngày này.</p>;
  if (!data.sections.length) return <p className="card eda-card">Không có nhóm báo cáo đủ dữ liệu.</p>;
  const multiple = ['A9', 'A10', 'A12'].includes(workflow) && data.sections.length > 1;
  const sections = multiple ? [data.sections.find((s) => s.key === (focus ?? key)) ?? data.sections[0]] : data.sections;
  return <>
    {!compact && <dl className="eda-periods">
      <div><dt>Kỳ đang xem</dt><dd>{compareLabel(data.current)}</dd></div>
      <div><dt>Kỳ trước</dt><dd>{compareLabel(data.previous)}</dd></div>
    </dl>}
    {workflow === 'A0' && <p>
      {fmtInt(data.current_reports)} báo cáo ở kỳ đang xem và {fmtInt(data.previous_reports)} báo cáo ở kỳ trước
      {' '}({signed(data.current_reports - (data.previous_reports ?? 0), ' báo cáo')}).
    </p>}

    {multiple && <label className="eda-selector">Biến cố
      <select aria-label="Biến cố đối chiếu" value={sections[0]?.key} onChange={(e) => (onFocus ?? setKey)(e.target.value)}>
        {data.sections.map((s) => <option key={s.key} value={s.key}>{symptomLabel(s.key)}</option>)}
      </select>
    </label>}
    {sections.map((section) => <CompareOne key={section.key} workflow={workflow} data={data} section={section} group={group} q={q} compact={compact} />)}
    <details className="eda-details eda-method"><summary>Cách tính</summary><p>{METHOD[workflow]}</p></details>
  </>;
}

function CurrentCompleteness() {
  const profile = useExploreApi((q) => apiGet('/surveillance/clinical-profile', { query: q }), 'eda:completeness');
  if (profile.loading) return <p role="status">Đang tải độ đầy đủ dữ liệu…</p>;
  if (profile.error) return <p role="alert" className="error">Không tải được độ đầy đủ dữ liệu. {profile.error}</p>;
  return profile.data && <DataCompleteness data={profile.data.data} className="card eda-card" heading="h3" />;
}

/** `compact`: bản tối giản cho trang EDA của quản trị (ẩn chú thích phụ và chi tiết PSI; dải cảnh báo nằm ngoài). */
/** Số liệu so sánh hai kỳ của một workflow, theo kỳ/bộ lọc của trang và nhóm/biến cố đang chọn trên URL. */
export function useEdaComparison(workflow: Workflow, groups: readonly Group[] = GROUPS) {
  const ctx = useExplore();
  const group = groups.find((g) => g === ctx.params.get('eda_group')) ?? groups[0];
  const symptom = workflow === 'A9' ? ctx.params.get('a9s') || ctx.applied.symptom : ctx.applied.symptom;
  const response = useExploreApi((q) => apiGet('/explore/eda-comparison/{workflow}', {
    path: { workflow }, query: { ...q, symptom, group },
  }), `eda:${workflow}:${group}:${symptom ?? ''}`);
  return { ctx, group, symptom, response };
}

export function EdaTab({ workflow, surveillance = false, compact = false, groups = GROUPS }: {
  workflow: Workflow; surveillance?: boolean; compact?: boolean; groups?: readonly Group[];
}) {
  const { ctx, group, symptom, response } = useEdaComparison(workflow, groups);
  const raw = !response.loading ? response.data?.data : undefined;
  // Kết cục tổng quát (A0) và top kỳ trước (A1) chỉ dùng ở trang EDA quản trị.
  const data = raw && { ...raw, sections: raw.sections.filter((s) => s.key !== 'outcome' && s.key !== 'previous_top') };
  const q = ctx.q;
  const focus = ctx.params.get('a12s') ?? undefined;
  const onFocus = (key: string) => ctx.setParam('a12s', key);
  let current: ReactNode;
  switch (workflow) {
    case 'A0': current = <>{!surveillance && <><StatCards currentOnly /><TrendCard currentOnly /></>}<CurrentCompleteness />
      {data && <div className="eda-composition">{data.sections.map((s) => <Composition section={s} key={s.key} />)}</div>}</>; break;
    case 'A1': current = data && q && <FrequencyCurrent data={data} q={q} totalOnly={surveillance} compact={compact} />; break;
    case 'A9': current = <OnsetCard surveillance={surveillance} />; break;
    case 'A10': current = <OutcomesCard surveillance={surveillance} />; break;
    case 'A11': current = <CooccurrenceCard surveillance={surveillance} />; break;
    case 'A12': current = data && q && <CurrentGroups data={data} group={group} q={q} focus={focus} onFocus={onFocus} compact={compact} />; break;
  }
  return (
    <div className="eda-workflow">
      {workflow === 'A12' && <label className="eda-selector">Phân nhóm
        <select aria-label="Phân nhóm" value={group} onChange={(e) => ctx.setParam('eda_group', e.target.value)}>
          {groups.map((g) => <option key={g} value={g}>{DIM_LABEL[g]}</option>)}
        </select>
      </label>}
      <section aria-labelledby="eda-current">
        <h2 id="eda-current" className="eda-period-heading">Kỳ đang xem</h2>
        {current ?? ((workflow === 'A1' || workflow === 'A12') &&
          (response.error ? <p role="alert" className="error">{response.error}</p>
            : !ctx.noData && <p role="status">Đang tải số liệu kỳ đang xem…</p>))}
      </section>
      <section aria-labelledby="eda-previous"><h2 id="eda-previous" className="eda-period-heading">So với kỳ trước</h2>
        {response.error ? <p role="alert" className="error">{response.error}</p>
          : data && q ? <Comparison key={JSON.stringify([q,group,symptom])} data={data} q={q} workflow={workflow} group={group}
            focus={workflow === 'A12' ? focus : undefined} onFocus={workflow === 'A12' ? onFocus : undefined} compact={compact} />
          : !ctx.noData && <p role="status">Đang tải đối chiếu…</p>}
      </section>
    </div>
  );
}
