import { useMemo } from 'react';
import type { ApiResponse } from '../../api/client';
import { axisStyle, Chart } from '../Chart';
import { ChartCard } from '../ChartCard';
import { fmtInt } from '../../lib/format';
import { fmtMonth, monthNum } from '../../lib/exploreLabels';
import type { chartTokens } from '../../lib/theme';
import { useCan } from '../../lib/permissions';
import { esc } from './heatmap';
import { EMPTY, toCardState, useExplore } from './context';

type TrendSeries = ApiResponse<'/explore/trend'>['data']['series'];
type Point = { period: 'current' | 'previous'; recv_month: string; month_index: number; n_reports: number; is_partial: boolean };

export function TrendCard({ currentOnly = false }: { currentOnly?: boolean }) {
  const ctx = useExplore();
  const { trend, applied } = ctx;
  const technical = useCan('technicalNames');
  const data = trend.data?.data;
  const series = useMemo(() => {
    const periods = data?.series ?? EMPTY;
    return currentOnly ? periods.filter((p) => p.period === 'current') : periods;
  }, [data?.series, currentOnly]);

  const option = useMemo(() => buildTrendOption(series, currentOnly), [series, currentOnly]);

  const partial = series.some((p) => p.is_partial);
  const state = toCardState(trend, ctx, !!data && series.length === 0);
  const dateWord = technical ? 'tháng nhận báo cáo (recvdate)' : 'tháng nhận báo cáo';
  return (
    <ChartCard
      title="Số báo cáo theo tháng nhận"
      subtitle={
        data
          ? `Số báo cáo khác nhau theo ${dateWord}${currentOnly ? ' trong kỳ đang xem' : ', kỳ hiện tại so với kỳ liền trước'}. Mẫu số tham chiếu: ${fmtInt(data.all_reports)} báo cáo trong kỳ hiện tại (chưa lọc).`
          : `Số báo cáo khác nhau theo ${dateWord}.`
      }
      n={data ? currentOnly ? fmtInt(data.total) : `${fmtInt(data.total)} (kỳ hiện tại) · ${fmtInt(data.previous_total)} (kỳ trước)` : undefined}
      meta={trend.data?.meta}
      rows={series}
      csvName="khampha_xuhuong.csv"
      state={state}
      warnings={[partial && 'Điểm mờ là tháng chưa đủ dữ liệu: kỳ cắt giữa tháng hoặc dữ liệu chưa tới cuối tháng.']}
      notes={[
        !currentOnly && 'Nhãn trục ngang "T7 / T1" là tháng của kỳ hiện tại / tháng cùng vị trí của kỳ trước (đường nét đứt); rê chuột để xem cả hai tháng kèm số báo cáo.',
        applied.symptom && `Chỉ tính báo cáo có triệu chứng “${applied.symptom}”.`,
      ]}
    >
      <Chart option={option} height={300} ariaLabel={currentOnly ? 'Biểu đồ đường số báo cáo theo tháng nhận trong kỳ' : 'Biểu đồ đường số báo cáo theo tháng nhận, kỳ hiện tại và kỳ trước'} />
    </ChartCard>
  );
}

/** Dựng option/mô hình biểu đồ (hàm thuần, không đụng DOM) để dùng lại trong smoke test. */
export function buildTrendOption(series: TrendSeries, currentOnly = false) {
    const cur: Point[] = series.filter((p) => p.period === 'current');
    const prev: Point[] = series.filter((p) => p.period === 'previous');
    const len = Math.max(cur.length, prev.length);
    const idx = Array.from({ length: len }, (_, i) => i);
    // Đường đầy đủ: điểm của tháng đủ. Đường mờ: các tháng chưa đủ, nối từ tháng đủ liền trước.
    const split = (pts: Point[]) => {
      const full: (number | null)[] = idx.map((i) => (pts[i] && !pts[i].is_partial ? pts[i].n_reports : null));
      const faded: (number | null)[] = idx.map((i) => {
        const p = pts[i];
        if (!p) return null;
        if (p.is_partial) return p.n_reports;
        const next = pts[i + 1];
        return next?.is_partial ? p.n_reports : null;
      });
      return { full, faded };
    };
    const c = split(cur);
    const p = split(prev);
    return (t: ReturnType<typeof chartTokens>) => ({
      animation: false,
      color: [t.series1, t.series2],
      grid: { left: 8, right: 16, top: 36, bottom: 8, containLabel: true },
      legend: {
        top: 0,
        data: currentOnly ? ['Kỳ hiện tại'] : ['Kỳ hiện tại', 'Kỳ trước'],
        textStyle: { color: t.textSecondary },
        icon: 'path://M0,5 L20,5 L20,7 L0,7 Z',
      },
      tooltip: {
        trigger: 'axis',
        confine: true,
        formatter: (ps: { dataIndex: number }[]) => {
          const i = ps[0]?.dataIndex ?? 0;
          const line = (name: string, pt: Point | undefined) =>
            pt
              ? `${esc(name)} ${fmtMonth(pt.recv_month)}: <b>${fmtInt(pt.n_reports)}</b> báo cáo${pt.is_partial ? ' (tháng chưa đủ)' : ''}`
              : `${esc(name)}: —`;
          return currentOnly ? line('Kỳ hiện tại', cur[i]) : `${line('Kỳ hiện tại', cur[i])}<br/>${line('Kỳ trước', prev[i])}`;
        },
      },
      xAxis: {
        type: 'category',
        // Nhãn ghép "T7 / T1": tháng của kỳ hiện tại / tháng cùng vị trí của kỳ trước (đường nét đứt).
        data: idx.map((i) =>
          cur[i] && prev[i] ? `T${monthNum(cur[i].recv_month)} / T${monthNum(prev[i].recv_month)}` : cur[i] ? `T${monthNum(cur[i].recv_month)}` : '',
        ),
        ...axisStyle(t),
      },
      yAxis: { type: 'value', name: 'Số báo cáo', nameTextStyle: { color: t.muted, fontSize: 11 }, ...axisStyle(t) },
      series: [
        { name: 'Kỳ hiện tại', type: 'line', data: c.full, symbol: 'circle', symbolSize: 8, lineStyle: { width: 2 }, itemStyle: { borderColor: t.surface, borderWidth: 2 } },
        ...(currentOnly ? [] : [
          { name: 'Kỳ trước', type: 'line', data: p.full, symbol: 'circle', symbolSize: 8, lineStyle: { width: 2, type: 'dashed' }, itemStyle: { borderColor: t.surface, borderWidth: 2 } },
        ]),
        { name: 'Kỳ hiện tại (chưa đủ)', type: 'line', color: t.series1, data: c.faded, symbol: 'circle', symbolSize: 8, lineStyle: { width: 2, opacity: 0.35 }, itemStyle: { opacity: 0.35 }, tooltip: { show: false } },
        ...(currentOnly ? [] : [
          { name: 'Kỳ trước (chưa đủ)', type: 'line', color: t.series2, data: p.faded, symbol: 'circle', symbolSize: 8, lineStyle: { width: 2, type: 'dashed', opacity: 0.35 }, itemStyle: { opacity: 0.35 }, tooltip: { show: false } },
        ]),
      ],
    });
}
