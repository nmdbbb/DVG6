import { useState } from 'react';
import { apiGet } from '../../api/client';
import type { components, paths } from '../../api/schema';
import { fmtInt, fmtNumber } from '../../lib/format';
import { fmtRange } from '../../lib/exploreLabels';
import { symptomLabel } from '../../lib/symptom_vi';
import { Chart, axisStyle } from '../Chart';
import { EdaBars } from './EdaBars';
import { VaersReportPreview } from '../doctor/VaersReportDetails';
import { useExplore, useExploreApi } from './context';

type Schemas = components['schemas'];
type Analysis = Schemas['ExtraAnalysis'];
type Table = Schemas['MetricTable'];
type Row = Schemas['MetricRow'];
type Col = Schemas['EdaMetricColumn'];
type Tree = Schemas['LineTree'];
type MapData = Schemas['EdaMap'];
type Histogram = Schemas['ScoreHistogram'];
export type ExtraWorkflow = paths['/explore/eda-method/{workflow}']['get']['parameters']['path']['workflow'];

export const EXTRA_TABS: { id: ExtraWorkflow; title: string }[] = [
  { id: 'A2', title: 'Tuổi × giới' },
  { id: 'A3', title: 'Liên hệ thống kê' },
  { id: 'A4', title: 'Cụm theo tuổi' },
  { id: 'A5', title: 'Luật kết hợp' },
  { id: 'A6', title: 'Bản đồ SOM' },
  { id: 'A7', title: 'Dị ứng và hãng' },
  { id: 'A8', title: 'Phân bố tuổi' },
  { id: 'noise', title: 'Báo cáo bất thường' },
];

export function isExtraWorkflow(id: string): id is ExtraWorkflow {
  return EXTRA_TABS.some((item) => item.id === id);
}

const percent = new Intl.NumberFormat('vi-VN', { maximumFractionDigits: 2 });
const PERIOD_TITLE = { current: 'Kỳ đang xem', previous: 'Kỳ trước' } as const;
const TERM_HEADERS = ['Triệu chứng', 'Vế điều kiện', 'Vế kết quả', 'Tổ hợp hiếm nhất'];
const shownLabel = (label: string, header: string) =>
  TERM_HEADERS.includes(header) ? label.split(' + ').map(symptomLabel).join(' + ') : label;

function metric(value: number | null | undefined, column: Pick<Col, 'unit'>, delta = false) {
  if (value == null) return '—';
  const prefix = delta && value > 0 ? '+' : '';
  if (column.unit === 'percent') return prefix + percent.format(value) + (delta ? ' điểm %' : '%');
  if (column.unit === 'probability' && value > 0 && value < 0.0001) return value.toExponential(2);
  return prefix + fmtNumber(value) + (column.unit === 'years' ? ' tuổi' : '');
}

function Value({ row, column, index, compare }: { row: Row; column: Col; index: number; compare: boolean }) {
  const now = row.current?.[index], before = row.previous?.[index];
  if (!compare) return <>{metric(now, column)}</>;
  return <div className="eda-metric">
    <div className="eda-two-values">
      <span aria-label={`Kỳ đang xem ${metric(now, column)}`}>{metric(now, column)}</span>
      <span aria-hidden="true">/</span>
      <span aria-label={`Kỳ trước ${metric(before, column)}`}>{metric(before, column)}</span>
    </div>
    {column.compare !== false && now != null && before != null &&
      <small className={`eda-delta ${now > before ? 'eda-up' : now < before ? 'eda-down' : ''}`}
        aria-label={`Chênh lệch ${metric(now - before, column, true)}`}>{metric(now - before, column, true)}</small>}
  </div>;
}

function DataTable({ table, compare }: { table: Table; compare: boolean }) {
  const [page, setPage] = useState(0);
  const batch = 20;
  const rows = compare ? table.rows : table.rows.filter((r) => r.current != null && r.current_visible !== false);
  if (!rows.length) return <p>Chưa có dữ liệu đủ điều kiện cho bảng này.</p>;
  return <>
    {compare && <p className="muted chart-copy">Mỗi ô đọc theo thứ tự <strong>kỳ đang xem / kỳ trước</strong>. Dòng dưới là chênh lệch.</p>}
    <div className="eda-table"><table>
      <thead><tr>{[...table.headers, ...table.columns.map((c) => c.label)].map((label) => <th scope="col" key={label}>{label}</th>)}</tr></thead>
      <tbody>{rows.slice(batch * page, batch * (page + 1)).map((row) => (
        <tr key={JSON.stringify(row.labels)}>
          {row.labels.map((label, i) => i === 0 ?
            <th scope="row" key={i}>{row.report_key ? <VaersReportPreview reportKey={row.report_key} /> : shownLabel(label, table.headers[i])}</th> :
            <td key={i}>{shownLabel(label, table.headers[i])}</td>)}
          {table.columns.map((column, i) => <td key={column.label}><Value row={row} column={column} index={i} compare={compare} /></td>)}
        </tr>
      ))}</tbody>
    </table></div>
    {rows.length > batch && <div className="eda-paging">
      <button type="button" className="btn-ghost" disabled={!page} onClick={() => setPage((v) => v - 1)}>Trang trước</button>
      <span>{fmtInt(batch * page + 1)}–{fmtInt(Math.min(rows.length, batch * (page + 1)))} / {fmtInt(rows.length)} dòng</span>
      <button type="button" className="btn-ghost" disabled={(page + 1) * batch >= rows.length} onClick={() => setPage((v) => v + 1)}>Trang sau</button>
    </div>}
  </>;
}

function ProfileHeatmap({ table, compare }: { table: Table; compare: boolean }) {
  const rows = compare ? table.rows : table.rows.filter((row) => row.current);
  const labels = [...new Set(rows.map((row) => row.labels[0]))];
  const cols = [...new Set(rows.map((row) => row.labels[1]))];
  const lookup = new Map(rows.map((row) => [JSON.stringify(row.labels), row]));
  const val = (r: Row) => {
    const a = r.current?.[0], b = r.previous?.[0];
    return a == null || (compare && b == null) ? null : compare ? a - b! : a;
  };
  const max = Math.max(1, ...rows.map((r) => Math.abs(val(r) ?? 0)));
  if (!rows.length) return null;
  return <div className="eda-table">
    <table aria-label={table.title + (compare ? ' · chênh lệch điểm phần trăm' : ' · tỷ trọng')}>
      <thead><tr><th scope="col">{table.headers[0]}</th>
        {cols.map((c) => <th scope="col" key={c}>{shownLabel(c, table.headers[1])}</th>)}</tr></thead>
      <tbody>{labels.map((label) => <tr key={label}><th scope="row">{shownLabel(label, table.headers[0])}</th>
        {cols.map((c) => {
          const row = lookup.get(JSON.stringify([label, c]));
          const score = row ? val(row) : null;
          const bg = score == null ? undefined : `color-mix(in srgb, var(--${score < 0 ? 'series-2' : 'accent'}) ${Math.abs(score) * 38 / max}%, transparent)`;
          return <td key={c} style={{backgroundColor:bg}} title={row ? PERIOD_TITLE.current + ' ' +
            (row.current ? `${row.current[1]}/${row.current[2]}` : '—') + (compare ?
              ' · ' + PERIOD_TITLE.previous + ' ' + (row.previous ? `${row.previous[1]}/${row.previous[2]}` : '—') : '') : undefined}
          >{metric(score, table.columns[0], compare)}</td>;
        })}
      </tr>)}</tbody>
    </table>
  </div>;
}

function TreePlot({ tree, label, maximum }: { tree: Tree; label: string; maximum: number }) {
  return <Chart ariaLabel={label} height={Math.max(270, tree.labels.length * 29 + 40)} minWidth={450} option={(t) => ({
    animation: false,
    grid: { left: 16, right: 18, bottom: 38, top: 10, containLabel: true },
    xAxis: { type: 'value', name: 'Khoảng cách cosine', nameLocation: 'middle', nameGap: 28, max: maximum,
      ...axisStyle(t), axisLabel: { color: t.muted, formatter: (v: number) => fmtNumber(v) } },
    yAxis: { type: 'value', min: 0, max: tree.labels.length * 10, interval: 5,
      ...axisStyle(t), splitLine: { show: false }, axisLabel: { color: t.muted, width: 165, overflow: 'truncate',
        formatter: (v: number) => v % 10 === 5 ? symptomLabel(tree.labels[(v - 5) / 10]) : '' } },
    series: tree.lines.map((data) => ({ type: 'line', showSymbol: false, data, lineStyle: { width: 2, color: t.series1 } })),
  })} />;
}

function AgePlot({ rows, compare }: { rows: Row[]; compare: boolean }) {
  const items = rows.flatMap((r) => (compare ? (['current','previous'] as const) : (['current'] as const))
    .flatMap((period) => r[period] ? [{ period, values:r[period]!, name:symptomLabel(r.labels[0]) }] : []));
  if (!items.length) return <p>Không có độ tuổi hợp lệ để vẽ.</p>;
  return <Chart ariaLabel={compare ? 'Biểu đồ hộp độ tuổi giữa hai kỳ' : 'Biểu đồ hộp độ tuổi trong kỳ'} height={Math.max(260, items.length * 28 + 70)} option={(t) => ({
    animation: false, grid: { left: 10, right: 24, top: 16, bottom: 40, containLabel: true },
    tooltip: { trigger: 'item', confine: true },
    xAxis: { type: 'value', min: 0, max: 120, name: 'Tuổi', nameLocation: 'middle', nameGap: 25, ...axisStyle(t) },
    yAxis: { type: 'category', inverse: true, ...axisStyle(t),
      data: items.map((a) => compare ? `${a.name} · ${PERIOD_TITLE[a.period]}` : a.name),
      axisLabel: { color: t.muted, width: 220, overflow: 'truncate' } },
    series: [{ type: 'boxplot', layout: 'vertical', boxWidth: [8, 18],
      data: items.map((a) => ({ value: a.values.slice(1, 6), itemStyle: { color: t.surface,
        borderColor: a.period === 'current' ? t.series1 : t.series2 } })) }],
  })} />;
}

function SomChart({ map, compare }: { map: MapData; compare: boolean }) {
  const data = map.current.map((v, i) => v == null || (compare && map.previous?.[i] == null)
    ? null : compare ? v - map.previous![i]! : v);
  if (data.every((v) => v == null)) return <p>Chưa đủ dữ liệu để đối chiếu phân bố trên bản đồ.</p>;
  const max = Math.max(map.unit === 'percent' ? 0.1 : 1, ...data.map((v) => Math.abs(v ?? 0)));
  const axes = (count: number) => Array.from({length:count}, (_, i) => String(i + 1));
  return <Chart ariaLabel={(compare ? 'Thay đổi · ' : '') + map.name} height={395} option={(t) => ({
    animation:false, grid: { left: 30, right: 18, top: 15, bottom: 62 },
    tooltip: { position: 'top', confine: true, trigger: 'item',
      valueFormatter: (v: unknown) => typeof v === 'number' ? metric(v, {unit: map.unit}, compare) : '—' },
    xAxis: { type:'category', data:axes(map.width), ...axisStyle(t) },
    yAxis: { type:'category', data:axes(map.height), inverse:true, ...axisStyle(t) },
    visualMap: { type:'continuous', min:compare ? -max : 0, max, dimension:2, calculable:false,
      orient:'horizontal', left:'center', bottom:8, textStyle:{ color:t.muted },
      inRange:{ color:compare ? [t.series2, t.grid, t.series1] : [t.grid, t.series1] } },
    series:[{ type:'heatmap', data:data.map((n, i) => [Math.floor(i / map.height), i % map.height, n]) }],
  })} />;
}

function SomPanel({ maps, compare }: { maps: MapData[]; compare: boolean }) {
  const [selected, setSelected] = useState(0);
  const available = compare ? maps.filter((m) => m.previous) : maps;
  const map = available[selected];
  if (!map) return null;
  return <div className="card eda-card">
    <h3>{compare ? 'Chênh lệch phân bố trên cùng bản đồ SOM' : 'Bản đồ SOM và trọng số triệu chứng'}</h3>
    {!compare && <label className="eda-selector">Lớp bản đồ
      <select aria-label="Lớp bản đồ SOM" value={selected} onChange={(e) => setSelected(Number(e.target.value))}>
        {available.map((m, i) => <option key={m.name} value={i}>{i < 2 ? m.name : symptomLabel(m.name)}</option>)}
      </select>
    </label>}
    <SomChart map={map} compare={compare} />
  </div>;
}

function ScoreChart({ data, compare }: { data: Histogram; compare: boolean }) {
  const proportions = (freq: number[]) => {
    const n = freq.reduce((sum, v) => sum + v, 0);
    return freq.map((v) => n ? 100 * v / n : null);
  };
  return <div className="card eda-card"><h3>{data.title}</h3>
    <Chart ariaLabel={data.title + (compare ? ' · hai kỳ' : ' · kỳ đang xem')} height={255} option={(t) => ({
      animation:false, grid:{ left:45, right:15, top:33, bottom:54 },
      color:[t.series1,t.series2], tooltip:{ trigger:'axis', confine:true,
        valueFormatter:(v:unknown) => typeof v === 'number' ? percent.format(v)+'%' : '—' },
      legend:{ textStyle:{color:t.muted} },
      xAxis:{ type:'category', data:data.bins, ...axisStyle(t),
        axisLabel:{ color:t.muted, rotate:32, fontSize:10 } },
      yAxis:{ type:'value', name:'% báo cáo', ...axisStyle(t) },
      series:[{ type:'bar', name:PERIOD_TITLE.current, data:proportions(data.current), barMaxWidth:28 },
        ...(compare && data.previous ? [{ type:'bar', name:PERIOD_TITLE.previous, data:proportions(data.previous), barMaxWidth:28 }] : [])],
    })} />
  </div>;
}

function LinkBars({ rows, compare, title }: { rows: Row[]; compare: boolean; title: string }) {
  const eligible = compare ? rows.filter((row) => row.current && row.previous)
    : rows.filter((row) => row.current && row.current_visible !== false);
  const measure = (row: Row) => (row.current?.[0] ?? 0) - (compare ? row.previous?.[0] ?? 0 : 0);
  const top = [...eligible].sort((a, b) => Math.abs(measure(b)) - Math.abs(measure(a))).slice(0, 12).reverse();
  if (!top.length) return null;
  return <Chart ariaLabel={title + (compare ? ' · chênh lệch số báo cáo' : ' · số báo cáo trong kỳ')}
    height={Math.max(200, top.length * 27 + 55)} option={(t) => ({
      animation: false, grid: { left: 8, right: 18, top: 5, bottom: 45, containLabel: true },
      tooltip: { trigger: 'axis', confine: true },
      xAxis: { type: 'value', name: compare ? 'Chênh lệch số báo cáo' : 'Số báo cáo',
        nameLocation: 'middle', nameGap: 27, ...axisStyle(t) },
      yAxis: { type: 'category', data: top.map((row) => `${row.labels[0]} · ${symptomLabel(row.labels[1])}`),
        ...axisStyle(t), axisLabel: { color: t.muted, width: 215, overflow: 'truncate' } },
      series: [{ type: 'bar', data: top.map((row) => ({
        value: measure(row), itemStyle: { color: measure(row) < 0 ? t.series2 : t.series1 },
      })) }],
    })} />;
}

function AssociationBars({ table, workflow }: { table: Table; workflow: 'A3' | 'A5' }) {
  const isRule = workflow === 'A5';
  const rows = table.rows.flatMap((row) => {
    if (!row.current || row.current_visible === false) return [];
    const value = row.current[isRule ? 2 : 0];
    if (value == null) return [];
    return [{
      label: row.labels.map((label, i) => shownLabel(label, table.headers[i])).join(' → '),
      value,
      detail: isRule ? `Support ${metric(row.current[0], table.columns[0])} · Confidence ${metric(row.current[1], table.columns[1])}`
        : `${fmtInt(row.current[5])} báo cáo`,
    }];
  }).sort((a, b) => b.value - a.value).slice(0, 10);
  return rows.length ? <EdaBars
    title={isRule ? 'Lift của các luật kết hợp trong kỳ đang xem' : 'Cramér’s V theo nhóm trong kỳ đang xem'}
    axisName={isRule ? 'Lift' : 'Cramér’s V'} unit="score" max={isRule ? undefined : 1}
    reference={isRule ? 1 : undefined} rows={rows} /> : null;
}

function Results({ workflow, data, compare, surveillance }: {
  workflow: ExtraWorkflow; data: Analysis; compare: boolean; surveillance: boolean;
}) {
  const currentTree = data.trees?.current, previousTree = data.trees?.previous;
  const maxTree = Math.max(0.1, ...[currentTree, previousTree].flatMap((tree) =>
    tree?.lines.flatMap((line) => line.map(([x]) => x)) ?? []));
  let tables = data.tables?.filter((t) => !compare || t.comparison !== false) ?? [];
  if (surveillance && workflow === 'A7') tables = tables.filter((t) => t.headers[0] === 'Dị nguyên');
  if (surveillance && workflow === 'A5') {
    tables = tables.map((t) => ({ ...t, rows: t.rows.filter((r) => r.labels.some((label) => label.includes(' + '))) }));
  }
  return <>
    {workflow === 'A4' && (currentTree || (compare && previousTree)) && <div className="card eda-card">
      <h3>Cây phân cụm hồ sơ tuổi</h3>
      {currentTree && <TreePlot tree={currentTree} maximum={maxTree} label="Cây phân cụm kỳ đang xem" />}
      {compare && (previousTree ? <><h4>Kỳ trước</h4><TreePlot tree={previousTree} maximum={maxTree} label="Cây phân cụm kỳ trước" /></> :
        <p>Kỳ trước cần ít nhất hai triệu chứng có báo cáo kèm tuổi đã biết để vẽ cây.</p>)}
    </div>}
    {workflow === 'A6' && <SomPanel maps={data.maps ?? []} compare={compare} />}
    {workflow === 'noise' && data.histograms?.map((hist) => <ScoreChart data={hist} compare={compare} key={hist.title} />)}
    {tables.map((table) => <div className="card eda-card" key={table.title}>
      <h3>{table.title}</h3>
      {table.note && <p className="muted">{table.note}</p>}
      {!compare && (workflow === 'A3' || workflow === 'A5') && <AssociationBars table={table} workflow={workflow} />}
      {workflow === 'A8' && <AgePlot rows={table.rows} compare={compare} />}
      {workflow === 'A7' && <LinkBars rows={table.rows} compare={compare} title={table.title} />}
      {table.heat ? <><ProfileHeatmap table={table} compare={compare} />
        <details className="eda-details"><summary>Xem số liệu và mẫu số</summary><DataTable table={table} compare={compare} /></details></>
        : <DataTable table={table} compare={compare} />}
    </div>)}
  </>;
}

export function ExtraEdaTab({ workflow, surveillance = false }: { workflow: ExtraWorkflow; surveillance?: boolean }) {
  const { q, noData, period } = useExplore();
  const result = useExploreApi((query) => apiGet('/explore/eda-method/{workflow}', { path:{workflow}, query }), 'method:'+workflow);
  const data = result.loading ? undefined : result.data?.data;
  const dates = (range: Analysis['previous']) => range?.start && range.end ? fmtRange(range.start, range.end) : '—';
  return <div className="eda-workflow" key={JSON.stringify(q)}>
    <section aria-labelledby="eda-current">
      <h2 id="eda-current" className="eda-period-heading">Kỳ đang xem</h2>
      {(result.error || period.error) && <p className="error" role="alert">{result.error || period.error}</p>}
      {!data && !noData && !result.error && !period.error && <p role="status">Đang tính dữ liệu theo kỳ…</p>}
      {data && <>
        <p className="muted chart-copy">{fmtInt(data.current_reports)} báo cáo trong phạm vi đã chọn</p>
        {data.current_reports ? <Results workflow={workflow} data={data} compare={false} surveillance={surveillance} /> : <p>Kỳ đang xem không có báo cáo theo bộ lọc này.</p>}
        {(!!data.notes?.length || !!data.features?.length) && <details className="eda-details eda-method">
          <summary>Cách tính</summary>
          {data.notes?.map((n) => <p className="muted" key={n}>{n}</p>)}
          {!!data.features?.length && <p>{data.features.length} triệu chứng · {data.features.map(symptomLabel).join(', ')}</p>}
        </details>}
      </>}
    </section>
    <section aria-labelledby="eda-previous">
      <h2 id="eda-previous" className="eda-period-heading">So với kỳ trước</h2>
      {data && (data.previous ? <>
        <dl className="eda-periods">
          <div><dt>Kỳ đang xem</dt><dd>{dates(data.current)} <small>{fmtInt(data.current_reports)} báo cáo</small></dd></div>
          <div><dt>Kỳ trước</dt><dd>{dates(data.previous)} <small>{fmtInt(data.previous_reports)} báo cáo</small></dd></div>
        </dl>
        {data.current_reports && data.previous_reports ? <Results workflow={workflow} data={data} compare surveillance={surveillance} /> :
          <p>Ít nhất một kỳ không có báo cáo theo bộ lọc này.</p>}
      </> : <p className="card eda-card">Kho chưa bao phủ đủ kỳ liền trước để so sánh khoảng ngày này.</p>)}
    </section>
  </div>;
}
