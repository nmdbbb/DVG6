import { useMemo } from 'react';
import type { ApiResponse } from '../../api/client';
import { fmtDec } from '../../lib/analysisLabels';
import { fmtInt } from '../../lib/format';
import { axisStyle, Chart } from '../Chart';
import { ChartCard } from '../ChartCard';
import type { chartTokens } from '../../lib/theme';
import { cardState, NoReports, pct, type ProfileRes, SMALL_SAMPLE_WARNING, Skeleton } from './shared';

type Onset = ApiResponse<'/doctor/symptom-profile'>['data']['onset'];

const days = (v: number | null) => (v == null ? '—' : `${fmtDec(v, 1)} ngày`);

function Tile({ label, value, hint }: { label: string; value: string; hint?: string }) {
  return (
    <div className="stat">
      <div className="stat-label">{label}</div>
      <div className="stat-value">{value}</div>
      {hint && <div className="stat-hint">{hint}</div>}
    </div>
  );
}

export const buildOnsetOption = (onset: Onset) => (t: ReturnType<typeof chartTokens>) => {
  const labels = onset.histogram.map((b) => (b.day >= onset.overflow_day ? `${b.day}+` : String(b.day)));
  return {
    animation: false,
    grid: { left: 8, right: 12, top: 12, bottom: 34, containLabel: true },
    tooltip: {
      trigger: 'axis',
      confine: true,
      formatter: (p: { dataIndex: number }[]) => {
        const b = onset.histogram[p[0].dataIndex];
        const label = b.day >= onset.overflow_day ? `từ ${b.day} ngày trở lên` : `ngày ${b.day}`;
        return `Khởi phát ${label}<br/>${fmtInt(b.n_reports)} báo cáo (${pct(onset.n_valid ? (100 * b.n_reports) / onset.n_valid : null)})`;
      },
    },
    xAxis: {
      type: 'category',
      data: labels,
      name: 'Số ngày từ tiêm đến khởi phát',
      nameLocation: 'middle',
      nameGap: 26,
      nameTextStyle: { color: t.muted, fontSize: 11 },
      ...axisStyle(t),
    },
    yAxis: { type: 'value', name: 'Số báo cáo', nameTextStyle: { color: t.muted, fontSize: 11 }, ...axisStyle(t) },
    series: [{ type: 'bar', data: onset.histogram.map((b) => b.n_reports), itemStyle: { color: t.series1 }, barCategoryGap: '20%' }],
  };
};

export function OnsetCard({ res }: { res: ProfileRes }) {
  const d = res.data?.data;
  const on = d?.onset;
  const option = useMemo(() => (on ? buildOnsetOption(on) : undefined), [on]);
  return (
    <ChartCard
      title="Thường xuất hiện sau tiêm bao lâu?"
      subtitle={
        d && on
          ? `Số ngày từ tiêm đến khởi phát, tính ở mức báo cáo. Mẫu số: ${fmtInt(on.n_valid)} báo cáo có ngày tiêm và khởi phát hợp lệ trên ${fmtInt(d.n)} báo cáo có triệu chứng.`
          : 'Số ngày từ tiêm đến khởi phát, tính ở mức báo cáo.'
      }
      n={on ? `${fmtInt(on.n_valid)} báo cáo có ngày hợp lệ` : undefined}
      meta={res.data?.meta}
      state={cardState(res)}
      warnings={[d?.small_sample && SMALL_SAMPLE_WARNING]}
      notes={['VAERS chỉ ghi một ngày khởi phát cho cả báo cáo, không riêng từng triệu chứng. Báo cáo thiếu hoặc sai ngày không được tính.']}
    >
      {!d || !on || !option ? (
        <Skeleton />
      ) : d.n === 0 ? (
        <NoReports />
      ) : on.n_valid === 0 ? (
        <NoReports>Không có báo cáo nào có đủ ngày tiêm và ngày khởi phát hợp lệ.</NoReports>
      ) : (
        <>
          <div className="stats">
            <Tile label="Trung vị" value={days(on.median_days)} hint="Một nửa số báo cáo xuất hiện sớm hơn mốc này" />
            <Tile label="Khoảng giữa (Q1–Q3)" value={on.q1_days == null || on.q3_days == null ? '—' : `${fmtDec(on.q1_days, 1)}–${fmtDec(on.q3_days, 1)} ngày`} hint="Một nửa số báo cáo nằm trong khoảng này" />
            <Tile label="Trong 7 ngày đầu" value={pct(on.pct_within_7d)} hint={`${fmtInt(on.n_within_7d)}/${fmtInt(on.n_valid)} báo cáo`} />
          </div>
          <Chart option={option} height={220} ariaLabel="Histogram số ngày từ tiêm đến khởi phát" />
        </>
      )}
    </ChartCard>
  );
}
