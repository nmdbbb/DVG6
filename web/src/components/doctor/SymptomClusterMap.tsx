import { useState } from 'react';
import type { components } from '../../api/schema';
import { fmtInt } from '../../lib/format';
import { Chart } from '../Chart';

type Point = components['schemas']['ClusterPoint'];
type MapGroup = { number: number; title: string; terms: string; reports: number };

const MAP_COLORS = ['#287bb7', '#8257b4', '#b86427', '#278564'];

function axisRange(values: number[], focus: boolean) {
  const sorted = [...values].sort((a, b) => a - b);
  const trimmed = focus && sorted.length >= 40 ? Math.floor(sorted.length * 0.025) : 0;
  const min = sorted[trimmed];
  const max = sorted[sorted.length - 1 - trimmed];
  const padding = Math.max((max - min) * 0.09, 0.04);
  return { min: min - padding, max: max + padding };
}

export function SymptomClusterMap({ points, groups }: { points: Point[]; groups: MapGroup[] }) {
  const [choice, setChoice] = useState('top');
  const [zoom, setZoom] = useState(true);
  const options = groups.filter((group) => points.some((point) => point.number === group.number));
  const active = options.find((group) => String(group.number) === choice);
  const top = options.filter(({ number }) => number > 0).slice(0, 4);
  const displayed = active ? [active] : top.length ? top : options.slice(0, 1);
  const numbers = new Set(displayed.map(({ number }) => number));
  const sample = points.filter((point) => numbers.has(point.number));
  if (!sample.length) return <p className="muted">Không có điểm để vẽ trong phạm vi này.</p>;

  const x = axisRange(sample.map((point) => point.x), zoom);
  const y = axisRange(sample.map((point) => point.y), zoom);
  const visible = sample.filter((point) => point.x >= x.min && point.x <= x.max && point.y >= y.min && point.y <= y.max);
  const outside = sample.length - visible.length;
  const series = displayed.map((group, index) => ({
    ...group,
    color: group.number < 0 ? undefined : MAP_COLORS[index],
    points: visible.filter((point) => point.number === group.number).map((point) => [point.x, point.y]),
  }));

  return <div className="cluster-map">
    <p className="cluster-copy">Mỗi điểm là một báo cáo trong mẫu vẽ. Điểm gần nhau thường có hồ sơ thuật ngữ tương tự trong hình chiếu. Hai trục là tọa độ UMAP, không có đơn vị lâm sàng. Kích thước vùng trên bản đồ không dùng để đếm báo cáo.</p>
    <div className="cluster-map-controls">
      <label className="cluster-map-select">
        <span>Nhóm hiển thị</span>
        <select value={active ? choice : 'top'} onChange={(event) => setChoice(event.target.value)}>
          <option value="top">{top.length === 4 ? 'Bốn cụm lớn nhất' : 'Các cụm lớn nhất'}</option>
          {options.map((group) => <option key={group.number} value={group.number}>
            {group.title}{group.terms ? ` · ${group.terms}` : ''}
          </option>)}
        </select>
      </label>
      <div className="cluster-zoom" role="group" aria-label="Khung bản đồ">
        <button className="btn-ghost" type="button" aria-pressed={zoom} onClick={() => setZoom(true)}>Phóng vùng chính</button>
        <button className="btn-ghost" type="button" aria-pressed={!zoom} onClick={() => setZoom(false)}>Toàn khung</button>
      </div>
    </div>
    <ul className="cluster-map-legend" aria-label="Chú thích màu các cụm">
      {series.map((group) => <li key={group.number}>
        <span className="cluster-map-dot" aria-hidden="true" style={{ backgroundColor: group.color }} />
        <div><strong>{group.title}</strong>
          <span>{group.terms || 'Hồ sơ còn phân tán trong không gian phân cụm'}</span></div>
        <small>{fmtInt(group.reports)} báo cáo</small>
      </li>)}
    </ul>
    <div className="cluster-map-plot">
      <Chart ariaLabel="Bản đồ UMAP các báo cáo VAERS" height={320} option={(tokens) => ({
        animation: false,
        grid: { top: 19, bottom: 52, left: 54, right: 22 },
        legend: { show: false },
        tooltip: {
          trigger: 'item', renderMode: 'richText', confine: true,
          formatter: (point: { seriesIndex: number }) => {
            const group = series[point.seriesIndex];
            return group ? [group.title, group.terms, `${fmtInt(group.reports)} báo cáo trong nhóm sau lọc`].filter(Boolean).join('\n') : '';
          },
        },
        xAxis: {
          type: 'value', ...x, splitNumber: 5, name: 'Chiều UMAP 1', nameLocation: 'middle', nameGap: 24,
          nameTextStyle: { color: tokens.textSecondary }, axisLabel: { show: false },
          axisTick: { show: false }, axisLine: { show: true, onZero: false, lineStyle: { color: tokens.axis } },
          splitLine: { show: true, lineStyle: { color: tokens.grid } },
        },
        yAxis: {
          type: 'value', ...y, splitNumber: 4, name: 'Chiều UMAP 2', nameLocation: 'middle', nameGap: 24,
          nameTextStyle: { color: tokens.textSecondary }, axisLabel: { show: false },
          axisTick: { show: false }, axisLine: { show: true, onZero: false, lineStyle: { color: tokens.axis } },
          splitLine: { show: true, lineStyle: { color: tokens.grid } },
        },
        series: series.map((group) => ({
          name: group.title, type: 'scatter', data: group.points, symbolSize: 7, clip: true,
          itemStyle: { color: group.color ?? tokens.muted, opacity: 0.66 },
          emphasis: { itemStyle: { opacity: 1 } },
        })),
      })} />
    </div>
    <p className="cluster-caption" role="status">
      <strong>{fmtInt(visible.length)} / {fmtInt(sample.length)} điểm trong khung.</strong>{' '}
      {outside > 0 && `${fmtInt(outside)} điểm nằm ngoài vùng phóng. `}
      Mẫu vẽ gồm tối đa 100 báo cáo mỗi nhóm. Số trong chú thích là tổng báo cáo của nhóm sau lọc.
    </p>
  </div>;
}
