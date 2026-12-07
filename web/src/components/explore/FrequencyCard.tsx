import { useMemo } from 'react';
import { apiGet, type ApiResponse } from '../../api/client';
import { axisStyle, Chart } from '../Chart';
import { ChartCard } from '../ChartCard';
import { fmtInt } from '../../lib/format';
import { fmtPctPts } from '../../lib/exploreLabels';
import { TOP_N } from '../../lib/exploreFilters';
import type { chartTokens } from '../../lib/theme';
import { esc } from './heatmap';
import { EMPTY, toCardState, useExplore, useExploreApi } from './context';

// Màu theo thực thể (hãng), không theo thứ hạng: lọc bớt hãng cũng không đổi màu của hãng còn lại.
const MAKERS = ['PFIZER-BIONTECH', 'MODERNA', 'JANSSEN'] as const;
type FrequencyRows = ApiResponse<'/explore/symptom-frequency'>['data'];

export function FrequencyCard() {
  const ctx = useExplore();
  const { applied } = ctx;
  const res = useExploreApi((q) => apiGet('/explore/symptom-frequency', { query: { ...q, top_n: TOP_N } }), 'a1');
  const rows = res.data?.data ?? EMPTY;

  const option = useMemo(() => buildFrequencyOption(rows), [rows]);

  const denoms = MAKERS.map((m) => ({ m, d: rows.find((r) => r.manufacturer === m)?.denominator })).filter((x) => x.d != null);
  const symptomCount = new Set(rows.map((r) => r.symptom)).size;
  const state = toCardState(res, ctx, !!res.data && rows.length === 0);
  return (
    <ChartCard
      title="Triệu chứng thường gặp theo hãng vắc xin"
      subtitle="% báo cáo của từng hãng có triệu chứng đó. Mẫu số mỗi hãng = số báo cáo khác nhau có vắc xin của hãng, trong kỳ và bộ lọc đang chọn; một báo cáo ghi nhiều hãng được tính ở từng hãng."
      n={denoms.length ? denoms.map((x) => `${x.m}: ${fmtInt(x.d)}`).join(' · ') : undefined}
      meta={res.data?.meta}
      rows={rows}
      csvName="khampha_trieuchung_theo_hang.csv"
      state={state}
      notes={[
        applied.symptom && `Chỉ hiển thị triệu chứng “${applied.symptom}”; mẫu số vẫn là toàn bộ báo cáo của hãng trong tập đang lọc.`,
        applied.manufacturer && `Chỉ hiển thị hãng ${applied.manufacturer}.`,
        !applied.symptom && symptomCount > 0 && `Hiển thị ${symptomCount} triệu chứng có nhiều báo cáo nhất; hãng OTHER và UNKNOWN không nằm trong biểu đồ này.`,
      ]}
    >
      <Chart option={option} height={Math.max(260, symptomCount * 52 + 70)} ariaLabel="Biểu đồ cột ngang: tỷ lệ báo cáo có từng triệu chứng theo hãng vắc xin" />
    </ChartCard>
  );
}

/** Dựng option/mô hình biểu đồ (hàm thuần, không đụng DOM) để dùng lại trong smoke test. */
export function buildFrequencyOption(rows: FrequencyRows) {
    // Triệu chứng sắp theo tổng số báo cáo của ba hãng (chỉ để sắp xếp hiển thị; số liệu giữ nguyên từ API).
    const total = new Map<string, number>();
    rows.forEach((r) => total.set(r.symptom, (total.get(r.symptom) ?? 0) + r.n_reports));
    const symptoms = [...total.keys()].sort((a, b) => total.get(b)! - total.get(a)!);
    const makers = MAKERS.filter((m) => rows.some((r) => r.manufacturer === m));
    return (t: ReturnType<typeof chartTokens>) => {
      const colors = [t.series1, t.series2, t.series3];
      return {
        animation: false,
        grid: { left: 8, right: 24, top: 36, bottom: 8, containLabel: true },
        legend: { top: 0, textStyle: { color: t.textSecondary } },
        tooltip: {
          trigger: 'item',
          confine: true,
          formatter: (p: { seriesName: string; name: string; data: { n: number; d: number; pct: number } }) =>
            `${esc(p.name)} — ${esc(p.seriesName)}<br/><b>${fmtPctPts(p.data.pct, 2)}</b> (${fmtInt(p.data.n)} / ${fmtInt(p.data.d)} báo cáo)`,
        },
        xAxis: { type: 'value', name: '% báo cáo của hãng', nameLocation: 'middle', nameGap: 28, nameTextStyle: { color: t.muted, fontSize: 11 }, ...axisStyle(t), axisLabel: { color: t.muted, fontSize: 11, formatter: '{value}%' } },
        yAxis: { type: 'category', inverse: true, data: symptoms, axisTick: { show: false }, axisLine: { lineStyle: { color: t.axis } }, axisLabel: { color: t.textSecondary, fontSize: 11 } },
        series: makers.map((m) => ({
          name: m,
          type: 'bar',
          barMaxWidth: 14,
          itemStyle: { color: colors[MAKERS.indexOf(m)], borderRadius: [0, 4, 4, 0] },
          data: symptoms.map((s) => {
            const r = rows.find((x) => x.symptom === s && x.manufacturer === m);
            return { value: r?.pct ?? 0, n: r?.n_reports ?? 0, d: r?.denominator ?? 0, pct: r?.pct ?? 0 };
          }),
        })),
      };
    };
}
