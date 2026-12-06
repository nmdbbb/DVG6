import { fmtPctPts } from '../../lib/exploreLabels';
import { fmtInt, fmtNumber } from '../../lib/format';
import { Chart, axisStyle } from '../Chart';
import { esc } from './heatmap';

type Bar = { label: string; value: number; axisLabel?: string; detail?: string };
type Unit = 'count' | 'percentage' | 'score';

/** Số liệu của kỳ đang xem. Bảng đi kèm giữ giá trị và mẫu số đầy đủ. */
export function EdaBars({ title, rows, unit, axisName, max, reference, compact = false, digits = 1 }: {
  title: string;
  rows: Bar[];
  unit: Unit;
  axisName: string;
  max?: number;
  reference?: number;
  compact?: boolean;
  digits?: number;
}) {
  if (!rows.length) return null;
  const format = (value: number) => unit === 'percentage' ? fmtPctPts(value, digits) :
    unit === 'count' ? fmtInt(value) : fmtNumber(value);

  return <Chart ariaLabel={title} height={Math.max(compact ? 172 : 214, rows.length * (compact ? 30 : 33) + 60)}
    option={(t) => ({
      animation: false,
      grid: { left: 10, right: 56, top: 6, bottom: 45, containLabel: true },
      tooltip: {
        trigger: 'item',
        confine: true,
        formatter: (p: { dataIndex: number }) => {
          const row = rows[p.dataIndex];
          return row ? `${esc(row.label)}<br/><strong>${format(row.value)}</strong>${row.detail ? ` · ${esc(row.detail)}` : ''}` : '';
        },
      },
      xAxis: {
        type: 'value', min: 0, max, interval: unit === 'percentage' && max === 100 ? (compact ? 50 : 25) : undefined,
        name: axisName, nameLocation: 'middle', nameGap: 27, nameTextStyle: { color: t.muted, fontSize: 11 },
        ...axisStyle(t),
        axisLabel: { color: t.muted, fontSize: 10, formatter: unit === 'percentage' ?
          (value: number) => fmtPctPts(value, Number.isInteger(value) ? 0 : digits) : format, hideOverlap: true },
        splitNumber: compact ? 2 : 4,
      },
      yAxis: {
        type: 'category', inverse: true, data: rows.map((row) => row.axisLabel ?? row.label), ...axisStyle(t),
        axisLabel: { color: t.textSecondary, fontSize: 11, width: compact ? 77 : 190, overflow: 'truncate', interval: 0 },
        axisLine: { show: false },
      },
      media: [{
        query: { maxWidth: 420 },
        option: {
          grid: { right: 48 },
          yAxis: { axisLabel: { width: compact ? 77 : 110 } },
          xAxis: { interval: unit === 'percentage' && max === 100 ? 50 : undefined },
        },
      }],
      series: [{
        type: 'bar', data: rows.map((row) => row.value), barMaxWidth: compact ? 14 : 19,
        itemStyle: { color: t.series1, borderRadius: [0, 3, 3, 0] },
        label: { show: true, position: 'right', color: t.text, fontSize: 11,
          formatter: (p: { value: number }) => format(p.value) },
        ...(reference == null ? {} : { markLine: {
          silent: true, symbol: 'none', lineStyle: { color: t.axis, type: 'dashed' },
          label: { show: false }, data: [{ xAxis: reference }],
        } }),
      }],
    })} />;
}
