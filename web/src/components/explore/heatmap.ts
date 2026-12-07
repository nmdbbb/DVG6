import { type chartTokens, mixHex, readableInk } from '../../lib/theme';

type Tokens = ReturnType<typeof chartTokens>;

export interface HeatCell {
  x: number;
  y: number;
  value: number | null;
  /** Chữ trong ô, vd. "12,3% · 120/980". */
  text: string;
  /** Nội dung tooltip (đã gồm cả số đếm và %). Văn bản thuần; hàm dựng sẽ escape. */
  tip: string;
  /** Ô trung tính (xám, không tham gia thang màu): đường chéo của ma trận đồng xuất hiện. */
  neutral?: boolean;
}

export const esc = (s: string) =>
  s.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;');

const clip = (s: string, n: number) => (s.length > n ? `${s.slice(0, n - 1)}…` : s);

/** Ngắt nhãn dài thành nhiều dòng theo từ (thay cho xoay nhãn, tránh nhãn chồng nhau). */
export function wrapLabel(s: string, width: number, maxLines = 3): string {
  const lines: string[] = [];
  let cur = '';
  for (const word of s.split(/\s+/)) {
    if (cur && (cur + ' ' + word).length > width) {
      lines.push(cur);
      cur = word;
    } else cur = cur ? `${cur} ${word}` : word;
  }
  if (cur) lines.push(cur);
  if (lines.length > maxLines) return [...lines.slice(0, maxLines - 1), clip(lines.slice(maxLines - 1).join(' '), width)].join('\n');
  return lines.join('\n');
}
/** Heatmap dùng chung: màu tuần tự từ `grid` đến `series1` (theo token nên sáng/tối đều đúng), chữ đổi màu theo độ đậm. */
export function heatmapOption(
  t: Tokens,
  o: {
    xs: string[];
    ys: string[];
    cells: HeatCell[];
    /** Giá trị lớn nhất của thang màu: chỉ tính từ các ô không trung tính. */
    max: number;
    xRotate?: number;
    /** Ngắt nhãn trục ngang thành nhiều dòng với độ rộng này (ký tự). */
    xWrap?: number;
    labelSize?: number;
  },
) {
  const max = o.max > 0 ? o.max : 1;
  const main = o.cells.filter((c) => !c.neutral);
  const neutral = o.cells.filter((c) => c.neutral);
  return {
    animation: false,
    grid: { left: 8, right: 12, top: 8, bottom: 8, containLabel: true },
    tooltip: {
      trigger: 'item',
      confine: true,
      formatter: (p: { data: { tip: string } }) => esc(p.data.tip).replace(/\n/g, '<br/>'),
    },
    xAxis: {
      type: 'category',
      data: o.xs,
      position: 'top',
      splitArea: { show: false },
      axisTick: { show: false },
      axisLine: { lineStyle: { color: t.axis } },
      axisLabel: {
        color: t.textSecondary,
        fontSize: 11,
        rotate: o.xRotate ?? 0,
        interval: 0,
        formatter: (v: string) => (o.xWrap ? wrapLabel(v, o.xWrap) : clip(v, 22)),
        lineHeight: 14,
      },
    },
    yAxis: {
      type: 'category',
      data: o.ys,
      inverse: true,
      axisTick: { show: false },
      axisLine: { lineStyle: { color: t.axis } },
      axisLabel: { color: t.textSecondary, fontSize: 11, formatter: (v: string) => clip(v, 34) },
    },
    // ECharts bắt buộc MỌI series heatmap phải được một visualMap phủ tới ("Heatmap must use with visualMap").
    // visualMap chính phủ series 0 (các ô tính màu); ô trung tính có visualMap ẩn riêng với một màu xám cố định.
    visualMap: [
      {
        show: false,
        type: 'continuous',
        min: 0,
        max,
        dimension: 2,
        seriesIndex: [0],
        inRange: { color: [t.grid, t.series1] },
      },
      ...(neutral.length
        ? [
            {
              show: false,
              type: 'continuous',
              min: 0,
              max: 1,
              dimension: 2,
              seriesIndex: [1],
              inRange: { color: [t.axis, t.axis] },
              outOfRange: { color: [t.axis] },
            },
          ]
        : []),
    ],
    series: [
      {
        type: 'heatmap',
        data: main.map((c) => ({
          value: [c.x, c.y, c.value],
          text: c.text,
          tip: c.tip,
          // chữ trắng trên ô đậm, chữ thường trên ô nhạt: đủ tương phản ở cả hai chế độ
          label: { color: c.value != null ? readableInk(mixHex(t.grid, t.series1, Math.min(c.value / max, 1))) : t.text },
        })),
        label: {
          show: true,
          fontSize: o.labelSize ?? 11,
          formatter: (p: { data: { text: string } }) => p.data.text,
        },
        itemStyle: { borderColor: t.surface, borderWidth: 2, borderRadius: 3 },
        emphasis: { itemStyle: { borderColor: t.text, borderWidth: 1 } },
      },
      ...(neutral.length
        ? [
            {
              type: 'heatmap',
              data: neutral.map((c) => ({
                value: [c.x, c.y, 0], // giá trị giữ chỗ cho visualMap; số thật nằm ở `text`
                text: c.text,
                tip: c.tip,
                label: { color: t.textSecondary },
              })),
              label: {
                show: true,
                fontSize: o.labelSize ?? 11,
                formatter: (p: { data: { text: string } }) => p.data.text,
              },
              itemStyle: { opacity: 0.55, borderColor: t.surface, borderWidth: 2, borderRadius: 3 },
              emphasis: { itemStyle: { borderColor: t.text, borderWidth: 1 } },
            },
          ]
        : []),
    ],
  };
}
