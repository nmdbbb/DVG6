import * as echarts from 'echarts';
import { useEffect, useRef, useState } from 'react';
import { fmtInt } from '../lib/format';
import { useTheme } from '../lib/themeMode';
import { chartTokens } from '../lib/theme';

type Tokens = ReturnType<typeof chartTokens>;

interface Props {
  /** Dựng option từ token màu hiện tại, để sáng/tối luôn đúng bậc màu. */
  option: (t: Tokens) => echarts.EChartsCoreOption;
  height?: number;
  /** Rộng tối thiểu (px): hẹp hơn thì khung cuộn ngang (heatmap trên màn hình nhỏ). */
  minWidth?: number;
  /** Canvas phù hợp hơn với scatter dày; SVG vẫn là mặc định cho các biểu đồ khác. */
  renderer?: 'svg' | 'canvas';
  ariaLabel: string;
  onPointClick?: (data: unknown) => void;
}

/** Option nền áp cho mọi biểu đồ (aria, font, tooltip theo token) rồi gộp option của từng card. */
export function withBase(t: Tokens, option: Props['option'], ariaLabel?: string): echarts.EChartsCoreOption {
  return {
    aria: { enabled: true, label: { description: ariaLabel } },
    textStyle: { fontFamily: 'system-ui, -apple-system, "Segoe UI", sans-serif', color: t.textSecondary },
    tooltip: {
      backgroundColor: t.surface,
      borderColor: t.axis,
      textStyle: { color: t.text, fontSize: 12 },
    },
    ...option(t),
  };
}

export function Chart({ option, height = 280, minWidth, renderer = 'svg', ariaLabel, onPointClick }: Props) {
  const ref = useRef<HTMLDivElement>(null);
  const chart = useRef<echarts.ECharts>();
  const { resolved: scheme } = useTheme();
  const [failure, setFailure] = useState<Error>();
  const onPointClickRef = useRef(onPointClick);
  onPointClickRef.current = onPointClick;

  useEffect(() => {
    if (!ref.current) return;
    chart.current = echarts.init(ref.current, undefined, { renderer });
    chart.current.on('click', (event) => onPointClickRef.current?.(event.data));
    const ro = new ResizeObserver(() => chart.current?.resize());
    ro.observe(ref.current);
    return () => {
      ro.disconnect();
      chart.current?.dispose();
    };
  }, [renderer]);

  useEffect(() => {
    try {
      chart.current?.setOption(withBase(chartTokens(), option, ariaLabel), true);
      setFailure(undefined);
    } catch (e) {
      // Lỗi cấu hình ECharts (vd. "Heatmap must use with visualMap"): ghi log rồi ném ở lúc render để
      // error boundary của card hiện thông báo thay vì làm trắng cả trang.
      console.error('[Chart] setOption lỗi:', e);
      setFailure(e instanceof Error ? e : new Error(String(e)));
    }
  }, [option, scheme, ariaLabel]);
  if (failure) throw failure;

  const box = <div ref={ref} role="img" aria-label={ariaLabel} style={{ width: '100%', minWidth, height }} />;
  return minWidth ? <div className="chart-scroll">{box}</div> : box;
}

/** Trục và lưới chuẩn: lưới mảnh, nhãn màu muted. */
export function axisStyle(t: Tokens) {
  return {
    axisLine: { lineStyle: { color: t.axis } },
    axisTick: { show: false },
    axisLabel: { color: t.muted, fontSize: 11, formatter: (v: number | string) => (typeof v === 'number' ? fmtInt(v) : v) },
    splitLine: { lineStyle: { color: t.grid } },
  };
}
