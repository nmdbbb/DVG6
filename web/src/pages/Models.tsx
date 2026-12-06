// Mô hình hỗ trợ (quản trị): EDA lệch phân phối + cảnh báo, train lại trên khoảng ngày mới, công bố mô hình + EDA tĩnh.
import { useEffect, useState, type FormEvent } from 'react';
import { Link, useSearchParams } from 'react-router-dom';
import { apiGetJson, apiPostJson } from '../api/client';
import { Chart, axisStyle } from '../components/Chart';
import { Info } from '../components/Info';
import { StatusBadge, type Tone } from '../components/QualityBadge';
import { SymptomClusterMap } from '../components/doctor/SymptomClusterMap';
import { type Density, FEATURES, label, TrainDensity } from '../components/doctor/UC8Live';
import { fmtMonth } from '../lib/exploreLabels';
import { CLUSTER_TERM_INFO, UC8_TERM_INFO } from '../lib/termLabels';
import { fmtDateTime, fmtInt, fmtPct } from '../lib/format';
import { symptomDisplayName } from '../lib/symptom_vi';
import type { chartTokens } from '../lib/theme';
import { useApi } from '../lib/useApi';
import '../models.css';

type Kind = 'uc8' | 'clusters';
type Window = { start: string; end: string } | null;
type VersionMeta = {
  version: string; published: boolean; trained_at?: string; window?: Window; reports?: number;
  threshold?: number; splits?: { test?: { roc_auc: number; prevalence: number } };
  clusters?: number; coverage?: number; stability?: number; representation?: string;
};
type Catalog = {
  data_min: string | null; data_max: string | null; default_window: Window;
} & Record<Kind, { published: string | null; versions: VersionMeta[]; history: { version: string; published_at: string; published_by: string }[] }>;
type Job = {
  id: string; kind: Kind; start: string; end: string; state: string; created_at: string; created_by: string;
  finished_at?: string; version?: string; error?: string; exported?: number;
};
type Status = 'ok' | 'watch' | 'retrain' | 'unknown';
type FeatureShift = { feature: string; psi: number | null; level: Status; train: Record<string, number>; current: Record<string, number> };
type Gap = { category: string; reports: number; observed_rate: number; expected_rate: number; z: number | null };
type Conditional = { feature: string; effect: number | null; p_value: number | null; level: Status; categories: Gap[] };
type Uc8Drift = {
  version: string; trained: Window; start: string; end: string; available: boolean; status: Status; reasons: string[];
  reports: number; observed_rate: number | null; expected_rate: number | null; effect: number | null; p_value: number | null;
  train_auc: number | null; current_auc: number | null; label: string[] | null;
  conditional: Conditional[]; features: FeatureShift[];
  curves: { feature: string; x: number[]; train: number[]; current: number[] }[];
  timeline: { month: string; reports: number; observed_rate: number; expected_rate: number; effect: number; feature: string; level: Status; psi: number | null }[];
};
type ClusterDrift = {
  version: string; trained: Window; start: string; end: string; status: Status; reasons: string[];
  reports: number; train_reports: number | null; psi: number | null;
  train_insufficient_share: number | null; current_insufficient_share: number | null;
  terms: { term: string; train: number; current: number }[];
  timeline: { month: string; reports: number; psi: number; insufficient_share: number }[];
};

const KIND_LABEL: Record<Kind, string> = { uc8: 'Hồi quy kết cục (UC8)', clusters: 'Phân cụm triệu chứng' };
const STATUS: Record<Status, { tone: Tone; text: string }> = {
  ok: { tone: 'good', text: 'Ổn định' },
  watch: { tone: 'warning', text: 'Cần theo dõi' },
  retrain: { tone: 'critical', text: 'Cần train lại' },
  unknown: { tone: 'neutral', text: 'Chưa đánh giá' },
};
const JOB_STATE: Record<string, { tone: Tone; text: string }> = {
  queued: { tone: 'neutral', text: 'Chờ' },
  exporting: { tone: 'warning', text: 'Xuất dữ liệu' },
  training: { tone: 'warning', text: 'Đang train' },
  succeeded: { tone: 'good', text: 'Xong' },
  failed: { tone: 'critical', text: 'Lỗi' },
};
const WATCH = 0.1;
const RETRAIN = 0.25;
const fmtPsi = (v: number | null | undefined) => (v == null ? '—' : v.toLocaleString('vi-VN', { maximumFractionDigits: 3 }));
const fmtAuc = (v: number | null | undefined) => (v == null ? '—' : v.toLocaleString('vi-VN', { maximumFractionDigits: 3 }));
const fmtWindow = (w: Window | undefined) => (w ? `${w.start} → ${w.end}` : '—');
const errorText = (e: unknown) => (e instanceof Error ? e.message : String(e));

function psiMarks(t: ReturnType<typeof chartTokens>, axis: 'x' | 'y') {
  return {
    silent: true, symbol: 'none',
    label: { color: t.muted, fontSize: 10, formatter: (p: { value: number }) => fmtPsi(p.value) },
    data: [
      { [axis === 'y' ? 'yAxis' : 'xAxis']: WATCH, lineStyle: { color: t.warning, type: 'dashed' } },
      { [axis === 'y' ? 'yAxis' : 'xAxis']: RETRAIN, lineStyle: { color: t.critical, type: 'dashed' } },
    ],
  };
}

function Alert({ status, reasons, kind }: { status: Status; reasons: string[]; kind: Kind }) {
  const s = STATUS[status];
  return <div className={`model-alert model-alert-${status}`} role={status === 'retrain' ? 'alert' : 'status'}>
    <StatusBadge tone={s.tone}>{s.text}</StatusBadge>
    {reasons.length > 0 && <ul>{reasons.map((r) => <li key={r}>{r}</li>)}</ul>}
    {status === 'retrain' && <Link className="btn-primary" to={`/models/train?kind=${kind}`}>Train lại</Link>}
  </div>;
}

function Timeline({ points, extra }: {
  points: { month: string; reports: number; psi: number; feature?: string }[];
  extra?: { name: string; values: number[] };
}) {
  if (!points.length) return null;
  return <Chart ariaLabel="PSI theo tháng" height={220} option={(t) => ({
    animation: false,
    legend: { top: 0, left: 0, textStyle: { color: t.textSecondary } },
    grid: { left: 8, right: extra ? 44 : 16, top: 30, bottom: 24, containLabel: true },
    tooltip: { trigger: 'axis', confine: true, formatter: (ps: { dataIndex: number }[]) => {
      const p = points[ps[0]?.dataIndex ?? 0];
      return `${fmtMonth(p.month)} · ${fmtInt(p.reports)} báo cáo<br/>PSI <b>${fmtPsi(p.psi)}</b>${p.feature ? ` (${FEATURES[p.feature] ?? p.feature})` : ''}`
        + (extra ? `<br/>${extra.name}: ${fmtPct(extra.values[ps[0]?.dataIndex ?? 0], 0)}` : '');
    } },
    xAxis: { type: 'category', data: points.map((p) => fmtMonth(p.month)), ...axisStyle(t), axisLabel: { color: t.muted, fontSize: 11 } },
    yAxis: [
      { type: 'value', min: 0, ...axisStyle(t), axisLabel: { color: t.muted, fontSize: 11 } },
      ...(extra ? [{ type: 'value', min: 0, max: 1, ...axisStyle(t), splitLine: { show: false },
        axisLabel: { color: t.muted, fontSize: 11, formatter: (v: number) => fmtPct(v, 0) } }] : []),
    ],
    series: [
      { name: 'PSI', type: 'line', symbolSize: 7, data: points.map((p) => p.psi), lineStyle: { width: 2.5, color: t.series1 },
        itemStyle: { color: t.series1 }, markLine: psiMarks(t, 'y') },
      ...(extra ? [{ name: extra.name, type: 'line', yAxisIndex: 1, symbolSize: 5, data: extra.values,
        lineStyle: { width: 1.5, type: 'dotted', color: t.series2 }, itemStyle: { color: t.series2 } }] : []),
    ],
  })} />;
}

const levelColor = (t: ReturnType<typeof chartTokens>, l: Status) =>
  l === 'retrain' ? t.critical : l === 'watch' ? t.warning : t.good;
const fmtPts = (v: number | null | undefined) => (v == null ? '—' : `${v.toLocaleString('vi-VN', { maximumFractionDigits: 1 })} điểm %`);

/** Theo tháng: tỷ lệ nghiêm trọng thực tế so với P(cờ | các trường) mà mô hình kỳ vọng; cột là mức lệch lớn nhất. */
function GapTimeline({ points }: { points: Uc8Drift['timeline'] }) {
  if (!points.length) return null;
  return <Chart ariaLabel="Thực tế và kỳ vọng theo tháng" height={260} option={(t) => ({
    animation: false,
    legend: { top: 0, left: 0, textStyle: { color: t.textSecondary } },
    grid: { left: 8, right: 8, top: 32, bottom: 24, containLabel: true },
    tooltip: { trigger: 'axis', confine: true, formatter: (ps: { dataIndex: number }[]) => {
      const p = points[ps[0]?.dataIndex ?? 0];
      return `${fmtMonth(p.month)} · ${fmtInt(p.reports)} báo cáo<br/>Thực tế <b>${fmtPct(p.observed_rate)}</b> · kỳ vọng ${fmtPct(p.expected_rate)}`
        + `<br/>Lệch lớn nhất: ${FEATURES[p.feature] ?? p.feature} ${fmtPts(p.effect)}`;
    } },
    xAxis: { type: 'category', data: points.map((p) => fmtMonth(p.month)), ...axisStyle(t), axisLabel: { color: t.muted, fontSize: 11 } },
    yAxis: [
      { type: 'value', min: 0, ...axisStyle(t), axisLabel: { color: t.muted, fontSize: 11, formatter: (v: number) => fmtPct(v, 0) } },
      { type: 'value', min: 0, ...axisStyle(t), splitLine: { show: false }, axisLabel: { color: t.muted, fontSize: 11, formatter: (v: number) => `${v}đ` } },
    ],
    series: [
      { name: 'Lệch (điểm %)', type: 'bar', yAxisIndex: 1, barMaxWidth: 18, data: points.map((p) => ({ value: p.effect, itemStyle: { color: levelColor(t, p.level), opacity: 0.35 } })) },
      { name: 'Mô hình kỳ vọng', type: 'line', symbolSize: 6, data: points.map((p) => p.expected_rate),
        lineStyle: { color: t.axis, width: 2, type: 'dashed' }, itemStyle: { color: t.axis } },
      { name: 'Thực tế', type: 'line', symbolSize: 7, data: points.map((p) => p.observed_rate),
        lineStyle: { color: t.critical, width: 2.5 }, itemStyle: { color: t.critical } },
    ],
  })} />;
}

/** P(cờ | nhóm) của một trường: chấm rỗng là mô hình kỳ vọng, chấm đặc là thực tế; đoạn nối là độ lệch. */
function GapDumbbell({ c }: { c: Conditional }) {
  const rows = [...c.categories].sort((a, b) => b.reports - a.reports).slice(0, 10);
  const max = Math.max(0.05, ...rows.flatMap((r) => [r.observed_rate, r.expected_rate])) * 1.1;
  return <figure>
    <figcaption>{FEATURES[c.feature] ?? c.feature}{c.feature === 'symptom_group' && <Info text={UC8_TERM_INFO} />} · {fmtPts(c.effect)}{' '}
      <StatusBadge tone={STATUS[c.level].tone}>{STATUS[c.level].text}</StatusBadge></figcaption>
    <Chart ariaLabel={`P(cờ | ${c.feature})`} height={rows.length * 26 + 44} option={(t) => ({
      animation: false,
      grid: { left: 6, right: 14, top: 6, bottom: 20, containLabel: true },
      tooltip: { trigger: 'item', confine: true, formatter: (p: { dataIndex: number }) => {
        const r = rows[p.dataIndex];
        return `${label(c.feature, r.category)} · ${fmtInt(r.reports)} báo cáo<br/>Thực tế <b>${fmtPct(r.observed_rate)}</b><br/>Kỳ vọng ${fmtPct(r.expected_rate)}`;
      } },
      xAxis: { type: 'value', min: 0, max, ...axisStyle(t), axisLabel: { color: t.muted, fontSize: 10, formatter: (v: number) => fmtPct(v, 0) } },
      yAxis: { type: 'category', inverse: true, data: rows.map((r) => `${label(c.feature, r.category)} (${fmtInt(r.reports)})`), ...axisStyle(t),
        axisLabel: { color: t.textSecondary, fontSize: 11 }, axisTick: { show: false } },
      series: [
        { type: 'bar', stack: 'gap', silent: true, barWidth: 3, itemStyle: { color: 'transparent' },
          data: rows.map((r) => Math.min(r.observed_rate, r.expected_rate)) },
        { type: 'bar', stack: 'gap', silent: true, barWidth: 3,
          data: rows.map((r) => ({ value: Math.abs(r.observed_rate - r.expected_rate),
            itemStyle: { color: r.z != null && Math.abs(r.z) >= 2.58 ? t.critical : t.axis } })) },
        { name: 'Kỳ vọng', type: 'scatter', symbolSize: 10, data: rows.map((r) => r.expected_rate),
          itemStyle: { color: t.surface, borderColor: t.axis, borderWidth: 2 } },
        { name: 'Thực tế', type: 'scatter', symbolSize: 10, data: rows.map((r) => r.observed_rate),
          itemStyle: { color: t.critical } },
      ],
    })} />
  </figure>;
}

function Uc8Shift({ data }: { data: Uc8Drift }) {
  const features = data.features;
  return <>
    <dl className="model-stats">
      <div><dt>Báo cáo mới</dt><dd>{fmtInt(data.reports)}</dd></div>
      <div><dt>Nghiêm trọng thực tế / kỳ vọng</dt><dd>{fmtPct(data.observed_rate)} / {fmtPct(data.expected_rate)}</dd></div>
      <div><dt>AUC test → mới</dt><dd>{fmtAuc(data.train_auc)} → {fmtAuc(data.current_auc)}</dd></div>
    </dl>
    <h3>Thực tế và kỳ vọng theo tháng</h3>
    <GapTimeline points={data.timeline} />
    <h3>P(cờ nghiêm trọng | trường)</h3>
    <div className="model-legend"><span className="expected">Kỳ vọng</span><span className="observed">Thực tế</span></div>
    <div className="model-grid">{data.conditional.map((c) => <GapDumbbell key={c.feature} c={c} />)}</div>
    {features.length > 0 && <details className="model-inputs">
      <summary>Phân phối đầu vào</summary>
      <Chart ariaLabel="PSI từng trường" height={features.length * 30 + 50} option={(t) => ({
        animation: false,
        grid: { left: 8, right: 40, top: 8, bottom: 24, containLabel: true },
        tooltip: { trigger: 'item', confine: true, formatter: (p: { dataIndex: number }) => `${FEATURES[features[p.dataIndex].feature]}: PSI <b>${fmtPsi(features[p.dataIndex].psi)}</b>` },
        xAxis: { type: 'value', min: 0, max: Math.max(0.3, ...features.map((f) => f.psi ?? 0)) * 1.1, ...axisStyle(t), axisLabel: { color: t.muted, fontSize: 11 } },
        yAxis: { type: 'category', inverse: true, data: features.map((f) => `PSI ${FEATURES[f.feature] ?? f.feature}`), ...axisStyle(t),
          axisLabel: { color: t.textSecondary, fontSize: 12 }, axisTick: { show: false } },
        series: [{ type: 'bar', barMaxWidth: 14,
          data: features.map((f) => ({ value: f.psi, itemStyle: { color: f.level === 'retrain' ? t.critical : f.level === 'watch' ? t.warning : t.series1 } })),
          markLine: psiMarks(t, 'x') }],
      })} />
      <div className="model-grid">
        {data.curves.map((c) => <figure key={c.feature}>
          <figcaption>{FEATURES[c.feature] ?? c.feature}</figcaption>
          <Chart ariaLabel={`Mật độ ${c.feature}`} height={180} option={(t) => ({
            animation: false,
            legend: { top: 0, right: 0, textStyle: { color: t.textSecondary, fontSize: 11 } },
            grid: { left: 6, right: 10, top: 26, bottom: 4, containLabel: true },
            tooltip: { trigger: 'axis', confine: true },
            xAxis: { type: 'value', min: 0, max: c.x[c.x.length - 1], ...axisStyle(t), axisLabel: { color: t.muted, fontSize: 10 } },
            yAxis: { type: 'value', ...axisStyle(t), axisLabel: { show: false } },
            series: [
              { name: 'Train', type: 'line', smooth: true, showSymbol: false, data: c.x.map((x, i) => [x, c.train[i]]),
                lineStyle: { color: t.axis, width: 2, type: 'dashed' }, itemStyle: { color: t.axis } },
              { name: 'Mới', type: 'line', smooth: true, showSymbol: false, data: c.x.map((x, i) => [x, c.current[i]]),
                lineStyle: { color: t.series1, width: 2 }, itemStyle: { color: t.series1 }, areaStyle: { opacity: 0.12, color: t.series1 } },
            ],
          })} />
        </figure>)}
      </div>
    </details>}
  </>;
}

function ClusterShift({ data }: { data: ClusterDrift }) {
  const terms = data.terms;
  return <>
    <dl className="model-stats">
      <div><dt>Báo cáo mới</dt><dd>{fmtInt(data.reports)}</dd></div>
      <div><dt>PSI thuật ngữ MedDRA<Info text={CLUSTER_TERM_INFO} label="Thuật ngữ MedDRA" /></dt><dd>{fmtPsi(data.psi)}</dd></div>
      <div><dt>Thiếu thuật ngữ<Info text="Báo cáo có dưới 2 thuật ngữ MedDRA mô hình dùng được, nên không phân cụm được." /></dt><dd>{fmtPct(data.train_insufficient_share)} → {fmtPct(data.current_insufficient_share)}</dd></div>
    </dl>
    <h3>PSI theo tháng</h3>
    <Timeline points={data.timeline} extra={{ name: 'Thiếu thuật ngữ', values: data.timeline.map((p) => p.insufficient_share) }} />
    <h3>Thuật ngữ MedDRA thay đổi nhiều nhất<Info text={CLUSTER_TERM_INFO} label="Thuật ngữ MedDRA" /></h3>
    <Chart ariaLabel="Thuật ngữ thay đổi nhiều nhất" height={terms.length * 28 + 50} option={(t) => ({
      animation: false,
      legend: { top: 0, right: 0, data: ['Train', 'Mới'], textStyle: { color: t.textSecondary, fontSize: 11 } },
      grid: { left: 8, right: 16, top: 26, bottom: 24, containLabel: true },
      tooltip: { trigger: 'item', confine: true, formatter: (p: { dataIndex: number }) => {
        const r = terms[p.dataIndex];
        return `${symptomDisplayName(r.term)}<br/>Train ${fmtPct(r.train)} → Mới <b>${fmtPct(r.current)}</b>`;
      } },
      xAxis: { type: 'value', min: 0, ...axisStyle(t), axisLabel: { color: t.muted, fontSize: 11, formatter: (v: number) => fmtPct(v, 0) } },
      yAxis: { type: 'category', inverse: true, data: terms.map((r) => symptomDisplayName(r.term)), ...axisStyle(t),
        axisLabel: { color: t.textSecondary, fontSize: 12 }, axisTick: { show: false } },
      series: [
        // Đoạn nối Train → Mới: cột trong suốt tới giá trị nhỏ hơn, rồi cột mảnh dài bằng độ chênh.
        { type: 'bar', stack: 'gap', silent: true, barWidth: 3, itemStyle: { color: 'transparent' },
          data: terms.map((r) => Math.min(r.train, r.current)) },
        { type: 'bar', stack: 'gap', silent: true, barWidth: 3,
          data: terms.map((r) => ({ value: Math.abs(r.current - r.train),
            itemStyle: { color: r.current > r.train ? t.series1 : t.axis, opacity: 0.55 } })) },
        { name: 'Train', type: 'scatter', symbolSize: 10, data: terms.map((r) => r.train), itemStyle: { color: t.axis } },
        { name: 'Mới', type: 'scatter', symbolSize: 10, data: terms.map((r) => r.current), itemStyle: { color: t.series1 } },
      ],
    })} />
  </>;
}

function DriftSection<T extends { status: Status; reasons: string[]; version: string; trained: Window }>({ kind, range, render }: {
  kind: Kind; range: { from?: string; to?: string }; render: (data: T) => JSX.Element;
}) {
  const query = new URLSearchParams(Object.entries({ recv_from: range.from, recv_to: range.to }).filter(([, v]) => v) as [string, string][]);
  const res = useApi(() => apiGetJson<{ data: T }>(`/admin/models/${kind}/drift?${query}`), `${kind}:${query}`);
  const data = res.data?.data;
  return <section className="card model-section">
    <div className="model-head">
      <h2>{KIND_LABEL[kind]}</h2>
      {data && <span className="muted">Phiên bản {data.version} · train {fmtWindow(data.trained)}</span>}
    </div>
    {res.loading && <p role="status">Đang tính…</p>}
    {res.error && <p className="muted">{res.error.includes('Chưa có mô hình') ? 'Chưa có mô hình.' : res.error}
      {' '}<Link to={`/models/train?kind=${kind}`}>Train</Link></p>}
    {data && <>
      <Alert status={data.status} reasons={data.reasons} kind={kind} />
      {render(data)}
    </>}
  </section>;
}

export function ModelEda() {
  const [params, setParams] = useSearchParams();
  const catalog = useApi(() => apiGetJson<{ data: Catalog }>('/admin/models'), 'models');
  const c = catalog.data?.data;
  // Ô ngày luôn hiện khoảng đang dùng: chọn trên URL, không thì khoảng mặc định (3 tháng gần nhất có dữ liệu).
  const from = params.get('recv_from') ?? c?.default_window?.start;
  const to = params.get('recv_to') ?? c?.default_window?.end;
  const set = (key: 'recv_from' | 'recv_to', value: string) => setParams((old) => {
    const next = new URLSearchParams(old);
    if (!value) { next.delete('recv_from'); next.delete('recv_to'); return next; }
    next.set(key, value);
    const other = key === 'recv_from' ? 'recv_to' : 'recv_from';
    if (!next.get(other)) next.set(other, (key === 'recv_from' ? to : from) ?? value);
    return next;
  }, { replace: true });
  const bad = !!from && !!to && from > to;
  return <div className="models-page">
    <h1>EDA mô hình</h1>
    <div className="model-range">
      <label>Dữ liệu mới từ <input type="date" value={from ?? ''} min={c?.data_min ?? undefined} max={c?.data_max ?? undefined}
        onChange={(e) => set('recv_from', e.target.value)} /></label>
      <label>đến <input type="date" value={to ?? ''} min={c?.data_min ?? undefined} max={c?.data_max ?? undefined}
        onChange={(e) => set('recv_to', e.target.value)} /></label>
      {c?.data_min && c.data_max && <span className="muted">Kho có {c.data_min} → {c.data_max}</span>}
    </div>
    {bad && <p role="alert" className="error">Ngày bắt đầu cần trước hoặc trùng ngày kết thúc.</p>}
    {catalog.error && <p role="alert" className="error">{catalog.error}</p>}
    {from && to && !bad && <>
      <DriftSection<Uc8Drift> kind="uc8" range={{ from, to }} render={(d) => <Uc8Shift data={d} />} />
      <DriftSection<ClusterDrift> kind="clusters" range={{ from, to }} render={(d) => <ClusterShift data={d} />} />
    </>}
  </div>;
}

// ---------------------------------------------------------------------------- train

function useJobs() {
  const [tick, setTick] = useState(0);
  const res = useApi(() => apiGetJson<{ data: Job[] }>('/admin/models/jobs'), `jobs:${tick}`);
  const active = res.data?.data.some((j) => ['queued', 'exporting', 'training'].includes(j.state));
  useEffect(() => {
    if (!active) return undefined;
    const id = window.setTimeout(() => setTick((n) => n + 1), 3000);
    return () => window.clearTimeout(id);
  }, [active, tick]);
  return { jobs: res.data?.data ?? [], refresh: () => setTick((n) => n + 1) };
}

export function ModelTrain() {
  const [params] = useSearchParams();
  const catalog = useApi(() => apiGetJson<{ data: Catalog }>('/admin/models'), 'models');
  const { jobs, refresh } = useJobs();
  const [kind, setKind] = useState<Kind>(params.get('kind') === 'clusters' ? 'clusters' : 'uc8');
  const [start, setStart] = useState('');
  const [end, setEnd] = useState('');
  const [size, setSize] = useState('25000');
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const c = catalog.data?.data;

  async function submit(event: FormEvent) {
    event.preventDefault();
    setBusy(true);
    setError('');
    try {
      await apiPostJson(`/admin/models/${kind}/train`, {
        start: start || c?.data_min, end: end || c?.data_max, sample_size: Number(size),
      });
      refresh();
    } catch (e) {
      setError(errorText(e));
    } finally {
      setBusy(false);
    }
  }

  return <div className="models-page">
    <h1>Train lại</h1>
    <section className="card model-section">
      <form className="model-form" onSubmit={(e) => void submit(e)}>
        <label>Mô hình
          <select value={kind} onChange={(e) => setKind(e.target.value as Kind)}>
            <option value="uc8">{KIND_LABEL.uc8}</option>
            <option value="clusters">{KIND_LABEL.clusters}</option>
          </select>
        </label>
        <label>Từ <input type="date" value={start || c?.data_min || ''} min={c?.data_min ?? undefined} max={c?.data_max ?? undefined}
          onChange={(e) => setStart(e.target.value)} /></label>
        <label>Đến <input type="date" value={end || c?.data_max || ''} min={c?.data_min ?? undefined} max={c?.data_max ?? undefined}
          onChange={(e) => setEnd(e.target.value)} /></label>
        {kind === 'clusters' && <label>Cỡ mẫu
          <input type="number" min={500} max={200000} step={500} value={size} onChange={(e) => setSize(e.target.value)} /></label>}
        <button type="submit" className="btn-primary" disabled={busy || !c}>{busy ? 'Đang gửi…' : 'Train'}</button>
      </form>
      {error && <p role="alert" className="error">{error}</p>}
    </section>
    <section className="card model-section">
      <h2>Job</h2>
      {jobs.length ? <div className="surveillance-table-scroll"><table className="model-table">
        <thead><tr><th>Mô hình</th><th>Khoảng</th><th>Trạng thái</th><th>Phiên bản</th><th>Bắt đầu</th><th>Người chạy</th></tr></thead>
        <tbody>{jobs.map((j) => <tr key={j.id}>
          <td>{KIND_LABEL[j.kind]}</td>
          <td>{j.start} → {j.end}{j.exported != null && <span className="muted"> · {fmtInt(j.exported)}</span>}</td>
          <td><StatusBadge tone={JOB_STATE[j.state]?.tone ?? 'neutral'}>{JOB_STATE[j.state]?.text ?? j.state}</StatusBadge>
            {j.error && <div className="model-error">{j.error}</div>}</td>
          <td>{j.version ? <Link to={`/models/publish?kind=${j.kind}&version=${j.version}`}>{j.version}</Link> : '—'}</td>
          <td>{fmtDateTime(j.created_at)}</td>
          <td>{j.created_by}</td>
        </tr>)}</tbody>
      </table></div> : <p className="muted">Chưa có job.</p>}
    </section>
  </div>;
}

// ---------------------------------------------------------------------------- publish

type ClusterEda = {
  version: string; clusters: { id: string; number: number; reports: number; terms: { term: string }[] }[];
  points: { number: number; x: number; y: number }[];
};

function StaticEda({ kind, version }: { kind: Kind; version: string }) {
  const res = useApi(() => apiGetJson<{ data: unknown }>(`/admin/models/${kind}/eda?version=${version}`), `${kind}:eda:${version}`);
  if (res.loading) return <p role="status">Đang tải…</p>;
  if (res.error) return <p className="error">{res.error}</p>;
  if (kind === 'uc8') {
    const density = (res.data?.data as { density?: Density | null }).density;
    return density ? <TrainDensity density={density} /> : <p className="muted">Gói này không có EDA tập train.</p>;
  }
  const data = res.data?.data as ClusterEda;
  const named = (n: number) => (n > 0 ? `Cụm ${n}` : n === -1 ? 'Chưa xếp cụm' : 'Thiếu thuật ngữ');
  return <div className="model-grid model-grid-wide">
    <SymptomClusterMap points={data.points} groups={data.clusters.map((c) => ({
      number: c.number, title: named(c.number), reports: c.reports,
      terms: c.terms.slice(0, 2).map((t) => symptomDisplayName(t.term)).join(', '),
    }))} />
    <table className="model-table">
      <thead><tr><th>Cụm</th><th>Báo cáo</th><th>Thuật ngữ MedDRA đặc trưng<Info text={CLUSTER_TERM_INFO} /></th></tr></thead>
      <tbody>{data.clusters.map((c) => <tr key={c.id}>
        <td>{named(c.number)}</td><td>{fmtInt(c.reports)}</td>
        <td>{c.terms.slice(0, 4).map((t) => symptomDisplayName(t.term)).join(', ')}</td>
      </tr>)}</tbody>
    </table>
  </div>;
}

function VersionTable({ kind, info, onPublished }: { kind: Kind; info: Catalog[Kind]; onPublished: () => void }) {
  const [params, setParams] = useSearchParams();
  const open = params.get('kind') === kind ? params.get('version') : null;
  const [busy, setBusy] = useState('');
  const [error, setError] = useState('');
  const toggle = (version: string) => setParams((old) => {
    const next = new URLSearchParams(old);
    if (open === version) { next.delete('version'); } else { next.set('kind', kind); next.set('version', version); }
    return next;
  }, { replace: true });

  async function publish(version: string) {
    if (!window.confirm(`Công bố ${KIND_LABEL[kind]} phiên bản ${version} cho bác sĩ?`)) return;
    setBusy(version);
    setError('');
    try {
      await apiPostJson(`/admin/models/${kind}/publish`, { version });
      onPublished();
    } catch (e) {
      setError(errorText(e));
    } finally {
      setBusy('');
    }
  }

  return <section className="card model-section">
    <h2>{KIND_LABEL[kind]}</h2>
    {error && <p role="alert" className="error">{error}</p>}
    {info.versions.length ? <div className="surveillance-table-scroll"><table className="model-table">
      <thead><tr><th>Phiên bản</th><th>Khoảng train</th><th>Báo cáo</th>
        {kind === 'uc8' ? <><th>AUC test</th><th>Ngưỡng</th></> : <><th>Số cụm</th><th>Độ phủ</th></>}
        <th>Trạng thái</th><th /></tr></thead>
      <tbody>{info.versions.map((v) => <tr key={v.version} className={open === v.version ? 'selected' : undefined}>
        <td><code>{v.version}</code></td>
        <td>{fmtWindow(v.window)}</td>
        <td>{fmtInt(v.reports)}</td>
        {kind === 'uc8' ? <><td>{fmtAuc(v.splits?.test?.roc_auc)}</td><td>{fmtPct(v.threshold)}</td></>
          : <><td>{fmtInt(v.clusters)}</td><td>{fmtPct(v.coverage)}</td></>}
        <td>{v.published ? <StatusBadge tone="good">Đang công bố</StatusBadge> : <StatusBadge tone="neutral">Ứng viên</StatusBadge>}</td>
        <td className="model-actions">
          <button type="button" className="btn-ghost" onClick={() => toggle(v.version)}>{open === v.version ? 'Ẩn EDA' : 'EDA tĩnh'}</button>
          {!v.published && <button type="button" className="btn-primary" disabled={!!busy} onClick={() => void publish(v.version)}>
            {busy === v.version ? 'Đang công bố…' : 'Công bố'}</button>}
        </td>
      </tr>)}</tbody>
    </table></div> : <p className="muted">Chưa có phiên bản. <Link to={`/models/train?kind=${kind}`}>Train</Link></p>}
    {open && info.versions.some((v) => v.version === open) && <StaticEda kind={kind} version={open} />}
    {info.history.length > 0 && <details className="model-history">
      <summary>Lịch sử công bố</summary>
      <ul>{info.history.map((h) => <li key={h.published_at + h.version}>{fmtDateTime(h.published_at)} · {h.version} · {h.published_by}</li>)}</ul>
    </details>}
  </section>;
}

export function ModelPublish() {
  const [tick, setTick] = useState(0);
  const catalog = useApi(() => apiGetJson<{ data: Catalog }>('/admin/models'), `models:${tick}`);
  const c = catalog.data?.data;
  return <div className="models-page">
    <h1>Công bố mô hình</h1>
    {catalog.error && <p role="alert" className="error">{catalog.error}</p>}
    {c && (['uc8', 'clusters'] as const).map((kind) =>
      <VersionTable key={kind} kind={kind} info={c[kind]} onPublished={() => setTick((n) => n + 1)} />)}
  </div>;
}
