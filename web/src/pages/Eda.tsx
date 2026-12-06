import { useMemo, useState } from 'react';
import { apiGet } from '../api/client';
import { Chart, axisStyle } from '../components/Chart';
import { compositionLabel, groupOrder } from '../components/explore/EdaComparison';
import {
  DumbbellChart,
  PairCard,
  PairNetwork,
  SlopeChart,
  signedPts,
  topByCurrent,
  useComparison,
} from '../components/explore/EdaCharts';
import { EMPTY, useExplore } from '../components/explore/context';
import { StatusBadge } from '../components/QualityBadge';
import { StatCard } from '../components/StatCard';
import { DIM_LABEL, fmtMonth, fmtPctPts, OUTCOME_LABEL } from '../lib/exploreLabels';
import { fmtInt } from '../lib/format';
import { symptomDisplayName } from '../lib/symptom_vi';
import type { chartTokens } from '../lib/theme';
import { useApi } from '../lib/useApi';
import { ExploreShell, type ShellTab } from './Explore';
import '../eda.css';


// "Tổng quan" giữ id A0 để khung nạp sẵn trend/summary.
const SECTIONS: ShellTab[] = [
  { id: 'A0', title: 'Tổng quan' },
  { id: 'symptoms', title: 'Triệu chứng' },
  { id: 'outcomes', title: 'Kết cục' },
];
const COMPOSITION = ['age_group', 'sex', 'manufacturer'] as const;

type TrendPoint = { period: string; recv_month: string; n_reports: number; is_partial: boolean };

/** Một trục thời gian liền: kỳ trước nét đứt xám nối sang kỳ này nét liền màu. Tháng chưa đủ chấm rỗng. */
function timelineOption(points: readonly TrendPoint[]) {
  const sorted = [...points].sort((a, b) => a.recv_month.localeCompare(b.recv_month));
  const months = [...new Set(sorted.map((p) => p.recv_month))];
  const at = (period: string) => months.map((m) => sorted.find((p) => p.period === period && p.recv_month === m));
  const prev = at('previous'), cur = at('current');
  const lastPrev = prev.reduce((last, p, i) => (p ? i : last), -1);
  return (t: ReturnType<typeof chartTokens>) => {
    const point = (p: TrendPoint | undefined, color: string) => p ? {
      value: p.n_reports,
      itemStyle: p.is_partial ? { color: t.surface, borderColor: color, borderWidth: 2 } : { color },
    } : null;
    return {
      animation: false,
      legend: { top: 0, left: 0, textStyle: { color: t.textSecondary } },
      grid: { left: 8, right: 16, top: 34, bottom: 24, containLabel: true },
      tooltip: { trigger: 'axis', confine: true,
        formatter: (ps: { dataIndex: number }[]) => {
          const p = cur[ps[0]?.dataIndex] ?? prev[ps[0]?.dataIndex];
          return p ? `${fmtMonth(p.recv_month)}: <b>${fmtInt(p.n_reports)}</b>${p.is_partial ? ' (chưa đủ tháng)' : ''}` : '';
        } },
      xAxis: { type: 'category', data: months.map(fmtMonth), boundaryGap: false, ...axisStyle(t),
        axisLabel: { color: t.muted, fontSize: 11 } },
      yAxis: { type: 'value', min: 0, ...axisStyle(t), axisLabel: { color: t.muted, fontSize: 11 } },
      series: [
        { name: 'Kỳ trước', type: 'line', color: t.axis, symbolSize: 7, lineStyle: { type: 'dashed', width: 2 },
          data: prev.map((p) => point(p, t.axis)) },
        // Kỳ này bắt đầu từ điểm cuối kỳ trước để đường không bị đứt.
        { name: 'Kỳ này', type: 'line', color: t.series1, symbolSize: 7, lineStyle: { width: 2.5 },
          data: cur.map((p, i) => p ? point(p, t.series1) : i === lastPrev ? { value: prev[i]!.n_reports, symbol: 'none' } : null) },
      ],
    };
  };
}

function Overview() {
  const { trend, summary, noData } = useExplore();
  const { data, status } = useComparison('A0');
  const [kind, setKind] = useState<(typeof COMPOSITION)[number]>('age_group');
  const t = trend.data?.data;
  const s = summary.data?.data;
  const series = t?.series ?? EMPTY;
  const option = useMemo(() => timelineOption(series), [series]);
  const section = data?.sections.find((x) => x.key === kind);
  const lines = (section?.rows ?? [])
    .filter((r) => r.current || r.previous)
    .sort((a, b) => kind === 'age_group' ? groupOrder.compare(a.key, b.key) : b.current - a.current)
    .map((row) => ({ label: compositionLabel(kind, row.key), row }));
  const loading = trend.loading || summary.loading;

  return <>
    <div className="stats">
      <StatCard label="Báo cáo" value={t && !noData ? fmtInt(t.total) : undefined}
        hint={t?.delta_pct != null ? `${signedPts(t.delta_pct)} so với kỳ trước` : undefined}
        loading={loading} error={trend.error} />
      <StatCard label="Nghiêm trọng" value={s && !noData ? fmtPctPts(s.serious_pct) : undefined}
        loading={loading} error={summary.error} />
    </div>
    {series.length > 0 && <div className="card eda-card">
      <h3>Theo tháng</h3>
      <Chart option={option} height={240} ariaLabel="Số báo cáo theo tháng" />
    </div>}
    {status ?? <PairCard title="Cơ cấu" workflow="A0" only={[kind]} lines={lines} stacked={kind !== 'age_group'} extra={
      <div className="seg" role="group" aria-label="Cơ cấu theo">
        {COMPOSITION.map((k) => <button key={k} type="button" className={k === kind ? 'on' : ''}
          aria-pressed={k === kind} onClick={() => setKind(k)}>{DIM_LABEL[k]}</button>)}
      </div>} />}
  </>;
}

function Symptoms() {
  const freq = useComparison('A1');
  const pairs = useComparison('A11');
  const symptomRows = (freq.data?.sections ?? []).filter((s) => s.key === 'frequency' || s.key === 'previous_top')
    .flatMap((s) => s.rows).sort((a, b) => b.current - a.current);
  return <>
    {freq.status ?? <PairCard title="Top triệu chứng" workflow="A1" only={['frequency']}
      chart={<SlopeChart rows={symptomRows} top={freq.data?.sections.find((s) => s.key === 'frequency')?.rows ?? []} />}
      lines={symptomRows.map((row) => ({ label: symptomDisplayName(row.key), row }))} />}
    {pairs.status ?? <PairCard title="Cặp đồng xuất hiện" workflow="A11"
      chart={<PairNetwork rows={pairs.data?.sections[0]?.rows ?? []} symptoms={symptomRows} />}
      lines={topByCurrent(pairs.data?.sections[0]?.rows ?? []).map((row) => ({
        label: (row.pair ?? row.key.split(' × ')).map(symptomDisplayName).join(' + '), row,
      }))} />}
  </>;
}

function Outcomes() {
  const { data, status } = useComparison('A0');
  const rows = data?.sections.find((x) => x.key === 'outcome')?.rows ?? [];
  const lines = rows.map((row) => ({ label: OUTCOME_LABEL[row.key as keyof typeof OUTCOME_LABEL] ?? row.key, row }));
  return status ?? <PairCard title="Kết cục" workflow="A0" only={['outcome']} lines={lines}
    chart={<DumbbellChart title="Kết cục" lines={lines} />} />;
}

function Section({ id }: { id: string }) {
  return <div className="eda-workflow">
    {id === 'symptoms' ? <Symptoms /> : id === 'outcomes' ? <Outcomes /> : <Overview />}
  </div>;
}

function QualityStatus() {
  const runs = useApi(() => apiGet('/meta/quality/runs'), 'eda:quality');
  const last = runs.data?.data[0];
  if (!last) return null;
  return last.n_error_failed ? <StatusBadge tone="critical">Quality không đạt</StatusBadge> : <StatusBadge tone="good">Quality đạt</StatusBadge>;
}

/** Trang "Tổng quan dữ liệu" của quản trị; `embedded` dùng lại nguyên nội dung cho tab Tổng quan của bác sĩ. */
export function Eda({ embedded = false }: { embedded?: boolean }) {
  return <ExploreShell title="Tổng quan dữ liệu" tabs={SECTIONS} compact periodOnly embedded={embedded}
    aside={embedded ? undefined : <QualityStatus />} render={(id) => <Section id={id} />} />;
}
