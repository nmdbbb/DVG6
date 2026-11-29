import { useMemo } from 'react';
import { apiGet, type ApiResponse } from '../../api/client';
import { axisStyle, Chart } from '../Chart';
import { ChartCard } from '../ChartCard';
import { Combobox } from '../Combobox';
import { downloadCsv } from '../../lib/csv';
import { fmtInt } from '../../lib/format';
import { fmtNumber } from '../../lib/format';
import type { chartTokens } from '../../lib/theme';
import { dimensionOptions } from './options';
import { esc } from './heatmap';
import { EMPTY, toCardState, useExplore, useExploreApi } from './context';

type OnsetData = ApiResponse<'/explore/onset'>['data'];
type OnsetTop = OnsetData['top'];
type OnsetHist = NonNullable<OnsetData['histogram']>;

const fmtDays = (v: number) => fmtNumber(Math.round(v * 10) / 10);

export function OnsetCard() {
  const ctx = useExplore();
  const { applied, params, setParam } = ctx;
  // Dropdown của card mặc định theo bộ lọc triệu chứng chung; chọn ở đây chỉ đổi riêng card này.
  const explicit = params.get('a9s') || applied.symptom || undefined;
  const res = useExploreApi((q) => apiGet('/explore/onset', { query: { ...q, symptom: explicit } }), `a9:${explicit ?? ''}`);
  // Chưa chọn triệu chứng: lấy phân bố theo ngày của triệu chứng đứng đầu (yêu cầu thứ hai, sau khi biết top 5).
  const defaultSym = explicit ? undefined : res.data?.data.top[0]?.symptom;
  const detail = useExploreApi(
    (q) =>
      defaultSym
        ? apiGet('/explore/onset', { query: { ...q, symptom: defaultSym } })
        : (Promise.resolve(undefined) as never),
    `a9d:${defaultSym ?? ''}`,
  );
  const symptom = explicit ?? defaultSym;
  const d = res.data?.data;
  const top = d?.top ?? EMPTY;

  const boxOption = useMemo(() => buildBoxOption(top), [top]);

  const detailData = explicit ? d : detail.data?.data;
  const hist = detailData?.histogram ?? null;
  const bins = useMemo(() => (hist ? binHistogram(hist) : null), [hist]);
  const histOption = useMemo(() => buildHistOption(bins), [bins]);

  const state = toCardState(res, ctx, !!d && top.length === 0);
  const sel = detailData?.selected;
  const detailLoading = !explicit && !!defaultSym && detail.loading && !detailData;
  return (
    <ChartCard
      title="Thời gian từ tiêm đến khởi phát"
      subtitle={
        d
          ? `Số ngày từ ngày tiêm đến ngày khởi phát, tính ở mức báo cáo (VAERS không có ngày riêng cho từng triệu chứng). 5 triệu chứng nhiều báo cáo nhất. Mẫu số: ${fmtInt(d.valid_onset_reports)} báo cáo có ngày tiêm và khởi phát hợp lệ trên ${fmtInt(d.cohort_reports)} báo cáo trong kỳ.`
          : 'Số ngày từ ngày tiêm đến ngày khởi phát, tính ở mức báo cáo.'
      }
      n={d ? `${fmtInt(d.valid_onset_reports)} báo cáo có ngày hợp lệ` : undefined}
      meta={res.data?.meta}
      rows={top}
      csvName="khampha_khoiphat_top5.csv"
      state={state}
      controls={
        <label>
          <span>Xem phân bố theo ngày của triệu chứng</span>
          <Combobox
            label="Triệu chứng cho biểu đồ phân bố theo ngày"
            value={explicit}
            placeholder={defaultSym ? `${defaultSym} (mặc định: đứng đầu)` : 'Chọn triệu chứng…'}
            fetchOptions={dimensionOptions('symptom')}
            onChange={(v) => setParam('a9s', v)}
          />
        </label>
      }
      warnings={[
        explicit && d && !sel && `Không có báo cáo nào có triệu chứng “${symptom}” kèm ngày khởi phát hợp lệ trong kỳ.`,
      ]}
      notes={['Hộp: Q1–Q3, vạch giữa là trung vị, râu theo 1,5 lần khoảng tứ phân vị.']}
    >
      <Chart option={boxOption} height={Math.max(220, top.length * 48 + 60)} ariaLabel="Biểu đồ hộp thời gian khởi phát của 5 triệu chứng hàng đầu" />
      {detailLoading && <p className="muted">Đang tải phân bố theo ngày…</p>}
      {sel && hist && hist.length > 0 && (
        <div className="subchart">
          <h3>
            {sel.symptom}: trung vị {fmtDays(sel.median_days)} ngày, Q1–Q3 {fmtDays(sel.q1_days)}–{fmtDays(sel.q3_days)} (n = {fmtInt(sel.report_count)} báo cáo có ngày hợp lệ)
          </h3>
          <p className="legend-note">
            Mỗi cột là một ngày từ 0 đến {HIST_DAYS} sau tiêm; các báo cáo khởi phát sau hơn {HIST_DAYS} ngày được gộp vào một cột “&gt;{HIST_DAYS}”
            {bins && <> ({fmtInt(bins[bins.length - 1].n)} báo cáo)</>}. Biểu đồ hộp phía trên vẫn dùng toàn bộ số ngày.
          </p>
          <Chart option={histOption} height={220} ariaLabel={`Biểu đồ cột số báo cáo theo từng ngày khởi phát của ${sel.symptom}`} />
          <button className="btn-ghost" onClick={() => downloadCsv('khampha_khoiphat_theongay.csv', hist)}>
            Tải CSV phân bố theo ngày
          </button>
        </div>
      )}
    </ChartCard>
  );
}

export const buildBoxOption = (top: OnsetTop) =>
  (t: ReturnType<typeof chartTokens>) => ({
      animation: false,
      grid: { left: 8, right: 24, top: 8, bottom: 30, containLabel: true },
      tooltip: {
        trigger: 'item',
        confine: true,
        formatter: (p: { dataIndex: number }) => {
          const s = top[p.dataIndex];
          return (
            `<b>${esc(s.symptom)}</b> (${fmtInt(s.report_count)} báo cáo có ngày hợp lệ)<br/>` +
            `Nhỏ nhất ${fmtDays(s.min_days)} · Q1 ${fmtDays(s.q1_days)} · Trung vị ${fmtDays(s.median_days)} · Q3 ${fmtDays(s.q3_days)} · Lớn nhất ${fmtDays(s.max_days)} ngày<br/>` +
            `0–1 ngày: ${fmtInt(s.reports_0_1_day)} · 2–7: ${fmtInt(s.reports_2_7_days)} · 8–30: ${fmtInt(s.reports_8_30_days)} · >30: ${fmtInt(s.reports_over_30_days)}`
          );
        },
      },
      xAxis: { type: 'value', name: 'Số ngày từ tiêm đến khởi phát', nameLocation: 'middle', nameGap: 26, nameTextStyle: { color: t.muted, fontSize: 11 }, ...axisStyle(t) },
      yAxis: {
        type: 'category',
        inverse: true,
        data: top.map((s) => `${s.symptom} (n=${fmtInt(s.report_count)})`),
        axisTick: { show: false },
        axisLine: { lineStyle: { color: t.axis } },
        axisLabel: { color: t.textSecondary, fontSize: 11 },
      },
      series: [
        {
          type: 'boxplot',
          layout: 'vertical',
          boxWidth: [8, 22],
          data: top.map((s) => [s.lower_whisker ?? s.min_days, s.q1_days, s.median_days, s.q3_days, s.upper_whisker ?? s.max_days]),
          itemStyle: { color: 'transparent', borderColor: t.series1, borderWidth: 2 },
          emphasis: { itemStyle: { borderColor: t.text } },
        },
      ],
    });

/** Số ngày vẽ từng cột trong histogram; phần còn lại gộp một cột. Chỉ ảnh hưởng cách vẽ: biểu đồ hộp và CSV giữ nguyên số liệu. */
export const HIST_DAYS = 30;

export interface HistBin {
  label: string;
  n: number;
  /** Cột gộp "> HIST_DAYS ngày". */
  merged: boolean;
}

/** Ngày 0..HIST_DAYS thành từng cột (ngày không có báo cáo = 0), mọi ngày sau đó cộng dồn vào một cột. */
export function binHistogram(hist: OnsetHist): HistBin[] {
  const byDay = new Map(hist.map((b) => [b.day, b.n_reports]));
  const bins: HistBin[] = Array.from({ length: HIST_DAYS + 1 }, (_, d) => ({
    label: String(d),
    n: byDay.get(d) ?? 0,
    merged: false,
  }));
  const rest = hist.filter((b) => b.day > HIST_DAYS).reduce((sum, b) => sum + b.n_reports, 0);
  bins.push({ label: `>${HIST_DAYS}`, n: rest, merged: true });
  return bins;
}

export const buildHistOption = (bins: HistBin[] | null) => (t: ReturnType<typeof chartTokens>) => ({
  animation: false,
  grid: { left: 8, right: 16, top: 12, bottom: 30, containLabel: true },
  tooltip: {
    trigger: 'axis',
    confine: true,
    formatter: (ps: { dataIndex: number }[]) => {
      const b = bins?.[ps[0].dataIndex];
      if (!b) return '';
      return b.merged
        ? `Hơn ${HIST_DAYS} ngày (gộp): <b>${fmtInt(b.n)}</b> báo cáo`
        : `Ngày ${b.label}: <b>${fmtInt(b.n)}</b> báo cáo`;
    },
  },
  xAxis: {
    type: 'category',
    data: (bins ?? []).map((b) => b.label),
    name: 'Ngày từ tiêm đến khởi phát',
    nameLocation: 'middle',
    nameGap: 26,
    nameTextStyle: { color: t.muted, fontSize: 11 },
    ...axisStyle(t),
    axisLabel: { color: t.muted, fontSize: 11, interval: 2 },
  },
  yAxis: { type: 'value', name: 'Số báo cáo', nameTextStyle: { color: t.muted, fontSize: 11 }, ...axisStyle(t) },
  series: [
    {
      type: 'bar',
      barMaxWidth: 18,
      data: (bins ?? []).map((b) => ({
        value: b.n,
        // cột gộp nhạt hơn để không bị đọc như một ngày
        itemStyle: { color: t.series1, opacity: b.merged ? 0.5 : 1, borderRadius: [3, 3, 0, 0] },
      })),
    },
  ],
});
