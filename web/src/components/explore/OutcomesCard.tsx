import { useMemo } from 'react';
import { apiGet, type ApiResponse } from '../../api/client';
import { Chart } from '../Chart';
import { ChartCard } from '../ChartCard';
import { fmtInt } from '../../lib/format';
import { fmtPctPts, OUTCOME_LABEL } from '../../lib/exploreLabels';
import { OUTCOMES, TOP_N } from '../../lib/exploreFilters';
import type { chartTokens } from '../../lib/theme';
import { type HeatCell, heatmapOption } from './heatmap';
import { EMPTY, toCardState, useExplore, useExploreApi } from './context';

type OutcomeRows = ApiResponse<'/explore/outcomes'>['data'];

export function OutcomesCard() {
  const ctx = useExplore();
  const { applied } = ctx;
  const res = useExploreApi(
    (q) => apiGet('/explore/outcomes', { query: { ...q, top_n: TOP_N } }),
    'a10',
  );
  const rows = res.data?.data ?? EMPTY;

  const { ys, option } = useMemo(() => buildOutcomes(rows), [rows]);

  const state = toCardState(res, ctx, !!res.data && rows.length === 0);
  return (
    <ChartCard
      title="Kết cục nghiêm trọng theo triệu chứng"
      subtitle="Mỗi ô: % báo cáo có triệu chứng (hàng) mà có cờ kết cục (cột), kèm số báo cáo có cờ / số báo cáo có triệu chứng. Mẫu số = số báo cáo khác nhau có triệu chứng đó trong kỳ và bộ lọc."
      n={ys.length ? `${fmtInt(ys.length)} triệu chứng; n của từng triệu chứng ghi cạnh tên` : undefined}
      meta={res.data?.meta}
      rows={rows}
      csvName="khampha_ketcuc_theo_trieuchung.csv"
      state={state}
      notes={[
        'Màu đậm hơn = % cao hơn. Cờ do người báo cáo ghi nhận, một báo cáo có thể có nhiều cờ; không phải bằng chứng nhân quả.',
        applied.outcome && `Đang lọc chỉ báo cáo có kết cục “${OUTCOME_LABEL[applied.outcome]}” nên cột này luôn là 100%.`,
        applied.symptom && `Chỉ hiển thị triệu chứng “${applied.symptom}”.`,
      ]}
    >
      <Chart option={option} height={Math.max(240, ys.length * 38 + 60)} minWidth={640} ariaLabel="Bản đồ nhiệt: tỷ lệ báo cáo có từng cờ kết cục theo triệu chứng" />
    </ChartCard>
  );
}

/** Dựng option/mô hình biểu đồ (hàm thuần, không đụng DOM) để dùng lại trong smoke test. */
export function buildOutcomes(rows: OutcomeRows) {
    const bySymptom = new Map<string, { rank: number; denominator: number }>();
    rows.forEach((r) => bySymptom.set(r.symptom, { rank: r.symptom_rank, denominator: r.denominator }));
    const symptoms = [...bySymptom.keys()].sort((a, b) => bySymptom.get(a)!.rank - bySymptom.get(b)!.rank);
    const ys = symptoms.map((s) => `${s} (n=${fmtInt(bySymptom.get(s)!.denominator)})`);
    const xs = OUTCOMES.map((o) => OUTCOME_LABEL[o]);
    const cells: HeatCell[] = [];
    let max = 0;
    for (const r of rows) {
      const y = symptoms.indexOf(r.symptom);
      const x = OUTCOMES.indexOf(r.outcome);
      if (y < 0 || x < 0) continue;
      max = Math.max(max, r.pct ?? 0);
      cells.push({
        x,
        y,
        value: r.pct,
        text: `${fmtPctPts(r.pct)} · ${fmtInt(r.n_reports)}/${fmtInt(r.denominator)}`,
        tip: `${r.symptom}\n${OUTCOME_LABEL[r.outcome]}: ${fmtPctPts(r.pct, 2)}\n${fmtInt(r.n_reports)} trên ${fmtInt(r.denominator)} báo cáo có triệu chứng này`,
      });
    }
    return {
      ys,
      option: (t: ReturnType<typeof chartTokens>) => heatmapOption(t, { xs, ys, cells, max, labelSize: 10 }),
    };
}
