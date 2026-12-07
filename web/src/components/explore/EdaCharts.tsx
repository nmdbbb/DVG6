// Biểu đồ so sánh hai kỳ dùng chung cho trang EDA quản trị và các mục EDA của trang bác sĩ.
import type { ReactNode } from 'react';
import type { components } from '../../api/schema';
import { fmtPctPts } from '../../lib/exploreLabels';
import { fmtInt } from '../../lib/format';
import { symptomDisplayName } from '../../lib/symptom_vi';
import { Chart, axisStyle } from '../Chart';
import { rate, useEdaComparison, type Group, type Workflow } from './EdaComparison';
import { ShiftStrip } from './ShiftStrip';

export type Row = components['schemas']['EdaMeasure'];
export type Line = { label: string; row: Row };

/** Top triệu chứng của bảng cặp; slope chart chỉ theo dõi top 5 để ít đường cắt nhau. */
const TOP = 10;
const SLOPE_TOP = 5;

export const pct = (row: Row, previous: boolean) =>
  previous ? rate(row.previous, row.previous_total) : rate(row.current, row.current_total);

export function signedPts(n: number | null) {
  if (n == null) return '—';
  const r = Number(n.toFixed(2));
  return `${r > 0 ? '+' : ''}${fmtPctPts(r, 2)}`;
}

export const delta = (row: Row) => {
  const a = pct(row, false), b = pct(row, true);
  return a == null || b == null ? null : a - b;
};

/** Tháp hai kỳ: kỳ trước bên trái, kỳ này bên phải, cùng thang % để so trực tiếp từng nhóm. */
export function PyramidChart({ title, lines }: { title: string; lines: Line[] }) {
  const max = Math.max(0, ...lines.flatMap((l) => [pct(l.row, true) ?? 0, pct(l.row, false) ?? 0]));
  const fmt = (v: number) => fmtPctPts(Math.abs(v), 1);
  return <Chart ariaLabel={`${title}: kỳ trước và kỳ này`} height={Math.max(200, lines.length * 30 + 70)} option={(t) => ({
    animation: false,
    color: [t.axis, t.series1],
    legend: { top: 0, textStyle: { color: t.textSecondary } },
    grid: { left: 8, right: 48, top: 30, bottom: 24, containLabel: true },
    tooltip: { trigger: 'axis', confine: true, axisPointer: { type: 'shadow' },
      valueFormatter: (v: unknown) => typeof v === 'number' ? fmt(v) : '—' },
    xAxis: { type: 'value', min: -max * 1.15, max: max * 1.15, ...axisStyle(t),
      axisLabel: { color: t.muted, fontSize: 11, formatter: (v: number) => fmtPctPts(Math.abs(v), 0) } },
    yAxis: { type: 'category', inverse: true, data: lines.map((l) => l.label), ...axisStyle(t),
      axisLabel: { color: t.textSecondary, width: 170, overflow: 'truncate' }, axisTick: { show: false } },
    series: [
      { name: 'Kỳ trước', type: 'bar', stack: 'p', barMaxWidth: 18, data: lines.map((l) => -(pct(l.row, true) ?? 0)),
        label: { show: true, position: 'left', color: t.textSecondary, fontSize: 11, formatter: (p: { value: number }) => fmt(p.value) } },
      { name: 'Kỳ này', type: 'bar', stack: 'p', barMaxWidth: 18, data: lines.map((l) => pct(l.row, false) ?? 0),
        label: { show: true, position: 'right', color: t.text, fontSize: 11, formatter: (p: { value: number }) => fmt(p.value) } },
    ],
  })} />;
}

/** Cột chồng 100%: mỗi kỳ một thanh chia theo nhóm. Nhóm không rõ luôn màu xám. */
export function StackChart({ title, lines }: { title: string; lines: Line[] }) {
  return <Chart ariaLabel={`${title}: cơ cấu hai kỳ`} height={170} option={(t) => {
    const palette = [t.series1, t.series2, t.series3, t.muted, t.grid];
    let i = 0;
    const colorOf = (key: string) => key.startsWith('UNKNOWN') ? t.axis : palette[i++ % palette.length];
    return {
      animation: false,
      legend: { top: 0, left: 0, textStyle: { color: t.textSecondary } },
      grid: { left: 8, right: 16, top: 34, bottom: 24, containLabel: true },
      tooltip: { trigger: 'axis', confine: true, axisPointer: { type: 'shadow' },
        valueFormatter: (v: unknown) => typeof v === 'number' ? fmtPctPts(v, 1) : '—' },
      xAxis: { type: 'value', min: 0, max: 100, ...axisStyle(t),
        axisLabel: { color: t.muted, fontSize: 11, formatter: (v: number) => fmtPctPts(v, 0) } },
      yAxis: { type: 'category', inverse: true, data: ['Kỳ trước', 'Kỳ này'], ...axisStyle(t),
        axisLabel: { color: t.textSecondary }, axisTick: { show: false } },
      series: lines.map(({ label, row }) => ({
        name: label, type: 'bar', stack: 'all', barWidth: 26,
        itemStyle: { color: colorOf(row.key), borderColor: t.surface, borderWidth: 1 },
        data: [pct(row, true) ?? 0, pct(row, false) ?? 0],
        label: { show: true, color: '#fff', fontSize: 11,
          formatter: (p: { value: number }) => p.value >= 6 ? fmtPctPts(p.value, 0) : '' },
      })),
    };
  }} />;
}

/** Một phép so sánh hai kỳ dạng tháp, bảng số liệu thu gọn. */
export function PairCard({ title, lines, workflow, only, extra, stacked = false, chart, shift = true }: {
  title: string; lines: Line[]; workflow: Workflow; only?: string[]; extra?: ReactNode; stacked?: boolean; chart?: ReactNode;
  /** Dải cảnh báo lệch phân phối (PSI): chỉ trang quản trị cần. */
  shift?: boolean;
}) {
  return (
    <div className="card eda-card">
      <div className="eda-card-head">
        <h3>{title}</h3>
        {extra}
      </div>
      {shift && <ShiftStrip workflow={workflow} only={only} />}
      {lines.length ? <>
        {chart ?? (stacked ? <StackChart title={title} lines={lines} /> : <PyramidChart title={title} lines={lines} />)}
        <details className="eda-details">
          <summary>Bảng</summary>
          <div className="eda-table"><table>
            <thead><tr><th scope="col"></th><th scope="col" className="eda-numeric">Kỳ trước</th>
              <th scope="col" className="eda-numeric">Kỳ này</th><th scope="col" className="eda-numeric">Δ</th></tr></thead>
            <tbody>{lines.map(({ label, row }) => {
              const a = pct(row, false), b = pct(row, true), d = delta(row);
              return <tr key={row.key}><th scope="row">{label}</th>
                <td className="eda-numeric">{fmtPctPts(b, 2)}<small>{fmtInt(row.previous)}</small></td>
                <td className="eda-numeric">{fmtPctPts(a, 2)}<small>{fmtInt(row.current)}</small></td>
                <td className={`eda-numeric eda-delta ${d ? (d > 0 ? 'eda-up' : 'eda-down') : ''}`}>{signedPts(d)}</td></tr>;
            })}</tbody>
          </table></div>
        </details>
      </> : <p>Không có dữ liệu.</p>}
    </div>
  );
}

/** Tải số liệu so sánh của một workflow rồi hiện trạng thái tải/lỗi chung. */
export function useComparison(workflow: Workflow, groups?: readonly Group[]) {
  const { ctx, response } = useEdaComparison(workflow, groups);
  const data = !response.loading ? response.data?.data : undefined;
  const status = response.error ? <p role="alert" className="error">{response.error}</p>
    : !data && !ctx.noData ? <p role="status">Đang tải…</p> : null;
  return { data, status };
}

/** Xếp hạng trong một kỳ (số báo cáo giảm dần, cùng số thì theo tên như backend); ngoài top thì null. */
function ranks(rows: Row[], previous: boolean) {
  const n = (r: Row) => (previous ? r.previous : r.current);
  const sorted = [...rows].filter((r) => n(r) > 0).sort((a, b) => n(b) - n(a) || (a.key < b.key ? -1 : 1));
  return new Map(sorted.slice(0, SLOPE_TOP).map((r, i) => [r.key, i + 1]));
}

/** Vị trí dọc của vùng "ngoài top": xếp theo giá trị, cách nhau nửa hàng, dưới vạch top. */
const OUT_START = SLOPE_TOP + 0.9, OUT_STEP = 0.55;

/**
 * Slope chart thứ hạng top triệu chứng giữa hai kỳ.
 * Triệu chứng vào hoặc rời top: nét đứt mờ nối với vùng "Ngoài top" (xếp theo %, không phải hạng thật).
 */
export function SlopeChart({ rows, top }: { rows: Row[]; top: Row[] }) {
  // Top kỳ này lấy đúng danh sách backend chọn, để đồng hạng ở ranh giới không lệch.
  const before = ranks(rows, true);
  const after = new Map(top.slice(0, SLOPE_TOP).map((r, i) => [r.key, i + 1]));
  const items = rows.filter((r) => before.has(r.key) || after.has(r.key));
  const outside = (inTop: Map<string, number>, previous: boolean) => new Map(
    items.filter((r) => !inTop.has(r.key))
      .sort((x, y) => (pct(y, previous) ?? 0) - (pct(x, previous) ?? 0))
      .map((r, i) => [r.key, OUT_START + i * OUT_STEP]),
  );
  const outBefore = outside(before, true), outAfter = outside(after, false);
  const bottom = OUT_START + Math.max(0, outBefore.size - 1, outAfter.size - 1) * OUT_STEP;
  const height = (bottom + 0.5) * 34 + 40;
  const grid = { top: 30, bottom: 8 };
  const yMin = 0.5, yMax = bottom + 0.3;
  // Vạch "ngoài top" kéo hết bề ngang (cả vùng nhãn) nên đặt theo pixel thay vì theo trục.
  const dividerY = grid.top + (SLOPE_TOP + 0.5 - yMin) / (yMax - yMin) * (height - grid.top - grid.bottom);
  return <div className="eda-slope"><Chart ariaLabel="Thứ hạng triệu chứng hai kỳ" height={height} option={(t) => ({
    animation: false,
    grid: { left: 200, right: 200, ...grid },
    tooltip: { trigger: 'item', confine: true, formatter: (p: { seriesIndex: number; dataIndex: number }) => {
      const r = items[p.seriesIndex];
      const prev = p.dataIndex === 0;
      const rank = (prev ? before : after).get(r.key);
      return `${symptomDisplayName(r.key)}<br/>${prev ? 'Kỳ trước' : 'Kỳ này'}: ${rank ? `#${rank}` : 'ngoài top'} · <b>${fmtPctPts(pct(r, prev), 2)}</b>`;
    } },
    xAxis: { type: 'category', data: ['Kỳ trước', 'Kỳ này'], position: 'top', boundaryGap: false,
      axisLine: { show: false }, axisTick: { show: false }, axisLabel: { color: t.textSecondary, fontWeight: 600 } },
    yAxis: { type: 'value', inverse: true, min: yMin, max: yMax, show: false },
    series: items.map((r, i) => {
      const a = before.get(r.key), b = after.get(r.key);
      const moved = !a || !b;
      const color = !a ? t.series1 : !b ? t.series2 : b < a ? t.series1 : b > a ? t.series2 : t.axis;
      const end = (rank: number | undefined, side: 'left' | 'right') => {
        const previous = side === 'left';
        const name = symptomDisplayName(r.key), value = fmtPctPts(pct(r, previous), 1);
        return {
          value: rank ?? (previous ? outBefore : outAfter).get(r.key),
          symbolSize: rank ? 7 : 4,
          label: { show: true, position: side, width: 185, overflow: 'truncate',
            color: rank ? t.text : color, fontSize: 11,
            formatter: () => (previous ? `${name}  ${value}` : `${value}  ${name}`) },
        };
      };
      return {
        type: 'line', color, symbol: 'circle',
        lineStyle: moved ? { width: 1.5, type: 'dashed', opacity: 0.5 } : { width: 2.5 },
        itemStyle: { opacity: moved ? 0.7 : 1 },
        emphasis: { focus: 'series' },
        data: [end(a, 'left'), end(b, 'right')],
        ...(i === 0 ? { markLine: { silent: true, symbol: 'none', data: [[{ x: '0%', y: dividerY }, { x: '100%', y: dividerY }]],
          lineStyle: { color: t.textSecondary, type: 'dashed', width: 1 },
          label: { position: 'insideStartTop', formatter: `Ngoài top ${SLOPE_TOP}`, color: t.textSecondary, fontSize: 11 } } } : {}),
      };
    }),
  })} /></div>;
}

export function topByCurrent(rows: Row[]) {
  return [...rows].sort((a, b) => (pct(b, false) ?? 0) - (pct(a, false) ?? 0)).slice(0, TOP);
}

/**
 * Đồ thị mạng đồng xuất hiện: nút là triệu chứng (cỡ theo % kỳ này), cạnh là cặp có báo cáo ở ít nhất một kỳ.
 * Cạnh dày theo % kỳ này; xanh tăng, cam giảm; nét đứt khi cặp chỉ có ở một kỳ (mới hoặc biến mất).
 */
export function PairNetwork({ rows, symptoms }: { rows: Row[]; symptoms: Row[] }) {
  const edges = rows.filter((r) => r.pair && (r.current || r.previous));
  const used = [...new Set(edges.flatMap((r) => r.pair!))];
  const freq = new Map(symptoms.map((r) => [r.key, r]));
  const size = (k: string) => {
    const r = freq.get(k);
    return r ? pct(r, false) ?? 0 : 0;
  };
  const maxNode = Math.max(0.01, ...used.map(size));
  const maxEdge = Math.max(0.01, ...edges.flatMap((r) => [pct(r, false) ?? 0, pct(r, true) ?? 0]));
  if (!edges.length) return <p>Không có cặp nào.</p>;
  return <>
    <Chart ariaLabel="Đồ thị mạng cặp triệu chứng" height={380} option={(t) => ({
      animation: false,
      tooltip: { confine: true, formatter: (p: { dataType: string; dataIndex: number }) => {
        if (p.dataType === 'edge') {
          const r = edges[p.dataIndex];
          const [a, b] = r.pair!.map(symptomDisplayName);
          return `${a} + ${b}<br/>Kỳ trước: ${fmtPctPts(pct(r, true), 2)} (${fmtInt(r.previous)})`
            + `<br/>Kỳ này: <b>${fmtPctPts(pct(r, false), 2)}</b> (${fmtInt(r.current)})`;
        }
        const k = used[p.dataIndex], r = freq.get(k);
        return `${symptomDisplayName(k)}${r ? `<br/>Kỳ này: <b>${fmtPctPts(pct(r, false), 1)}</b>` : ''}`;
      } },
      series: [{
        type: 'graph', layout: 'circular', circular: { rotateLabel: false },
        left: 160, right: 160, top: 40, bottom: 40,
        label: { show: true, position: 'right', color: t.text, fontSize: 11 },
        emphasis: { focus: 'adjacency', lineStyle: { width: 6 } },
        data: used.map((k, i) => ({
          name: k, value: size(k),
          symbolSize: 14 + 30 * Math.sqrt(size(k) / maxNode),
          itemStyle: { color: t.surface, borderColor: t.textSecondary, borderWidth: 1.5 },
          // Bố cục vòng tròn của ECharts đặt nút i ở góc (i + 0,5)·360°/n; nút nửa trái đặt nhãn sang trái.
          label: { formatter: () => symptomDisplayName(k),
            position: Math.cos((2 * Math.PI * (i + 0.5)) / used.length) < -0.01 ? 'left' : 'right' },
        })),
        links: edges.map((r) => {
          const now = pct(r, false) ?? 0, before = pct(r, true) ?? 0;
          const once = !r.current || !r.previous;
          return {
            source: r.pair![0], target: r.pair![1],
            lineStyle: {
              width: 1 + 9 * Math.max(now, once ? before : 0) / maxEdge,
              color: now > before ? t.series1 : now < before ? t.series2 : t.axis,
              type: once ? 'dashed' : 'solid', opacity: once ? 0.7 : 0.9, curveness: 0.08,
            },
          };
        }),
      }],
    })} />
    <p className="eda-legend">
      <span className="eda-up">━ tăng</span> <span className="eda-down">━ giảm</span> ┅ chỉ có ở một kỳ<br />Nét dày = % kỳ này
    </p>
  </>;
}

/**
 * Dumbbell: mỗi hàng hai chấm (xám = kỳ trước, màu = kỳ này) nối bằng một đoạn.
 * Đoạn xanh khi tăng, cam khi giảm; độ dài đoạn chính là mức thay đổi.
 */
export function DumbbellChart({ title, lines }: { title: string; lines: Line[] }) {
  const pts = lines.map(({ row }) => ({ before: pct(row, true) ?? 0, now: pct(row, false) ?? 0 }));
  const max = Math.max(0.01, ...pts.flatMap((p) => [p.before, p.now]));
  return <Chart ariaLabel={`${title}: kỳ trước và kỳ này`} height={lines.length * 44 + 70} option={(t) => {
    const tone = (i: number) => pts[i].now > pts[i].before ? t.series1 : pts[i].now < pts[i].before ? t.series2 : t.axis;
    // Nhãn đặt ra phía ngoài đoạn nối: chấm nhỏ hơn bên trái, chấm lớn hơn bên phải.
    const side = (i: number, previous: boolean) => (previous ? pts[i].before <= pts[i].now : pts[i].now < pts[i].before) ? 'left' : 'right';
    return {
      animation: false,
      legend: { top: 0, left: 0, data: ['Kỳ trước', 'Kỳ này'], textStyle: { color: t.textSecondary } },
      grid: { left: 8, right: 48, top: 34, bottom: 24, containLabel: true },
      tooltip: { trigger: 'axis', confine: true, axisPointer: { type: 'none' },
        valueFormatter: (v: unknown) => typeof v === 'number' ? fmtPctPts(v, 2) : '—' },
      xAxis: { type: 'value', min: 0, max: Math.ceil(max * 1.15), ...axisStyle(t),
        axisLabel: { color: t.muted, fontSize: 11, formatter: (v: number) => fmtPctPts(v, 0) } },
      yAxis: { type: 'category', inverse: true, data: lines.map((l) => l.label), ...axisStyle(t),
        axisLabel: { color: t.textSecondary }, axisTick: { show: false }, axisLine: { show: false } },
      series: [
        { type: 'custom', silent: true, tooltip: { show: false }, data: pts.map((p, i) => [p.before, p.now, i]),
          renderItem: (_: unknown, api: { value: (d: number) => number; coord: (v: number[]) => number[] }) => {
            const i = api.value(2);
            const a = api.coord([api.value(0), i]), b = api.coord([api.value(1), i]);
            return { type: 'line', shape: { x1: a[0], y1: a[1], x2: b[0], y2: b[1] },
              style: { stroke: tone(i), lineWidth: 4, opacity: 0.6 } };
          } },
        { name: 'Kỳ trước', type: 'scatter', symbolSize: 12, itemStyle: { color: t.axis }, z: 3,
          data: pts.map((p, i) => ({ value: [p.before, i],
            label: { show: true, position: side(i, true), color: t.textSecondary, fontSize: 11, formatter: () => fmtPctPts(p.before, 1) } })) },
        { name: 'Kỳ này', type: 'scatter', symbolSize: 14, itemStyle: { color: t.series1 }, z: 4,
          data: pts.map((p, i) => ({ value: [p.now, i],
            label: { show: true, position: side(i, false), color: t.text, fontWeight: 600, fontSize: 11, formatter: () => fmtPctPts(p.now, 1) } })) },
      ],
    };
  }} />;
}

