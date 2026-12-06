// Tab Mô hình khi chưa có gói kiểm định UC8: chấm điểm một báo cáo bằng trọng số worker đang nạp
// (models/uc8/<version>.joblib).
import { useState, type FormEvent } from 'react';
import { apiGetJson, apiPostJson } from '../../api/client';
import { fmtPctPts, valueLabel } from '../../lib/exploreLabels';
import { fmtInt } from '../../lib/format';
import { useApi } from '../../lib/useApi';
import { Chart, axisStyle } from '../Chart';
import { Info } from '../Info';
import { StatusBadge } from '../QualityBadge';
import { UC8_TERM_INFO } from '../../lib/termLabels';
import '../../uc8.css';

type Coefficient = { feature: string; category: string; reference: string; log_odds: number; odds_ratio: number };
type DensityFeature = {
  kind: 'kde' | 'categorical'; x: number[]; categories: string[]; serious: number[]; other: number[];
  missing?: Record<string, number> | null;
};
export type Density = { reports: number; serious: number; bandwidth: string; features: Record<string, DensityFeature> };
type ModelInfo = {
  version: string; threshold: number; intercept: number; levels: Record<string, string[]>; coefficients: Coefficient[];
  density?: Density | null;
};
type Form = { age_group: string; sex: string; manufacturer: string; dose: string; onset_days: string; symptom_count: string };
type Contribution = Coefficient;
type Prediction = {
  version: string; score: number; threshold: number; predicted_serious_flag: boolean;
  intercept: number | null; contributions: Contribution[];
};

export const FEATURES: Record<string, string> = {
  age_group: 'Nhóm tuổi',
  sex: 'Giới tính',
  manufacturer: 'Hãng vắc xin',
  dose: 'Liều',
  onset_group: 'Ngày khởi phát bệnh',
  symptom_group: 'Số triệu chứng ghi nhận',
  onset_days: 'Ngày khởi phát bệnh',
  symptom_count: 'Số triệu chứng ghi nhận',
};
const DENSITY_FIELDS = ['age_group', 'sex', 'manufacturer', 'dose', 'onset_days', 'symptom_count'] as const;
const GROUPS = ['age_group', 'sex', 'manufacturer', 'dose'] as const;

const order = (v: string) => {
  const n = Number.parseInt(v, 10);
  return Number.isNaN(n) ? Number.MAX_SAFE_INTEGER : n;
};
export function label(feature: string, raw: string) {
  if (raw === 'MULTIPLE') return 'Nhiều giá trị';
  if (raw === 'UNKNOWN') return 'Không rõ';
  if (feature === 'age_group' || feature === 'sex' || feature === 'manufacturer') return valueLabel(feature, raw);
  if (feature === 'dose') return `Liều ${raw}`;
  if (feature === 'onset_group') return `${raw} ngày`;
  if (feature === 'symptom_group') return `${raw} triệu chứng`;
  return raw;
}

const sigmoid = (z: number) => 1 / (1 + Math.exp(-z));
const times = (x: number) => `×${x.toLocaleString('vi-VN', { maximumFractionDigits: x >= 10 ? 1 : 2 })}`;

/**
 * Giải thích điểm dạng bảng: mỗi trường so với hồ sơ tham chiếu (điểm nền = sigmoid(intercept)).
 * Khác tham chiếu thì odds nhân với OR của nhóm: ↑ tăng, ↓ giảm; |log OR| < 0,05 coi như không đổi.
 */
function Explanation({ result }: { result: Prediction }) {
  if (result.intercept == null || !result.contributions.length) return null;
  const base = sigmoid(result.intercept) * 100;
  const reference = result.contributions
    .map((c) => `${FEATURES[c.feature] ?? c.feature}: ${label(c.feature, c.reference)}`).join('; ');
  const rows = [...result.contributions].sort((a, b) => Math.abs(b.log_odds) - Math.abs(a.log_odds));
  const effect = (c: Contribution) => {
    if (c.category === c.reference) return <span className="uc8-effect-same">như mức nền</span>;
    if (Math.abs(c.log_odds) < 0.05) return <span className="uc8-effect-same">gần như không đổi ({times(c.odds_ratio)})</span>;
    return c.log_odds > 0
      ? <span className="uc8-effect-up">↑ tăng {times(c.odds_ratio).slice(1)} lần</span>
      : <span className="uc8-effect-down">↓ giảm còn {times(c.odds_ratio).slice(1)} lần</span>;
  };
  return <div className="uc8-explain">
    <h3>Vì sao ra điểm này <Info text={`Mức nền là điểm của hồ sơ tham chiếu — ${reference}. Mỗi trường khác hồ sơ này làm nguy cơ (odds) tăng hoặc giảm theo số lần ghi bên cạnh.`} /></h3>
    <p>Mức nền <strong>{fmtPctPts(base, 1)}</strong> → báo cáo này <strong>{fmtPctPts(result.score * 100, 1)}</strong></p>
    <table className="uc8-effects">
      <tbody>
        {rows.map((c) => <tr key={c.feature}>
          <th scope="row">{FEATURES[c.feature] ?? c.feature}</th>
          <td>{label(c.feature, c.category)}</td>
          <td>{effect(c)}</td>
        </tr>)}
      </tbody>
    </table>
  </div>;
}


/** Mật độ trên tập train của từng trường, tách theo nhãn nghiêm trọng; vạch dọc là giá trị đang nhập. */
export function TrainDensity({ density, form }: { density: Density; form?: Form }) {
  const fmt = (v: number) => v.toLocaleString('vi-VN', { maximumFractionDigits: 3 });
  return <div className="uc8-density">
    <h4>Phân bố trên tập train</h4>
    <p className="uc8-density-legend">
      <span className="serious">Có kết cục nghiêm trọng ({fmtInt(density.serious)})</span>
      <span className="other">Không ({fmtInt(density.reports - density.serious)})</span>
    </p>
    <div className="uc8-density-grid">
      {DENSITY_FIELDS.map((field) => {
        const f = density.features[field];
        if (!f) return null;
        const value = form?.[field];
        const kde = f.kind === 'kde';
        const marked = value === undefined ? undefined : kde ? (value === '' ? undefined : Number(value)) : value;
        const xs = kde ? f.x : f.categories;
        return <figure key={field}>
          <figcaption>{FEATURES[field]}</figcaption>
          <Chart ariaLabel={`Mật độ ${FEATURES[field]} trên tập train`} height={170} option={(t) => ({
            animation: false,
            grid: { left: 6, right: 10, top: 10, bottom: 4, containLabel: true },
            tooltip: { trigger: 'axis', confine: true, valueFormatter: (v: number) => fmt(v) },
            xAxis: kde
              ? { type: 'value', min: 0, max: f.x[f.x.length - 1], ...axisStyle(t), axisLabel: { color: t.muted, fontSize: 10 } }
              : { type: 'category', data: xs.map((c) => label(field, String(c))), boundaryGap: true, ...axisStyle(t),
                axisLabel: { color: t.muted, fontSize: 10, interval: 0, rotate: xs.length > 4 ? 30 : 0 } },
            yAxis: { type: 'value', ...axisStyle(t), axisLabel: { show: false }, splitLine: { lineStyle: { color: t.grid } } },
            series: (['serious', 'other'] as const).map((key) => ({
              name: key === 'serious' ? 'Nghiêm trọng' : 'Không',
              type: 'line', smooth: kde, showSymbol: !kde, symbolSize: 6,
              data: kde ? f.x.map((x, i) => [x, f[key][i]]) : f[key],
              lineStyle: { width: 2, color: key === 'serious' ? t.critical : t.series1 },
              itemStyle: { color: key === 'serious' ? t.critical : t.series1 },
              areaStyle: { opacity: 0.12, color: key === 'serious' ? t.critical : t.series1 },
              ...(key === 'serious' && marked !== undefined && (!kde || Number.isFinite(marked)) ? {
                markLine: { silent: true, symbol: 'none', label: { show: false },
                  lineStyle: { color: t.text, type: 'dashed' },
                  data: [{ xAxis: kde ? Math.min(Number(marked), f.x[f.x.length - 1]) : label(field, String(marked)) }] },
              } : {}),
            })),
          })} />
        </figure>;
      })}
    </div>
  </div>;
}

function ScoreForm({ model }: { model: ModelInfo }) {
  const pick = (feature: string, preferred: string) =>
    model.levels[feature]?.includes(preferred) ? preferred : model.levels[feature]?.[0] ?? 'UNKNOWN';
  const [form, setForm] = useState<Form>({
    age_group: pick('age_group', '31-50'), sex: pick('sex', 'F'),
    manufacturer: pick('manufacturer', 'PFIZER-BIONTECH'), dose: pick('dose', '1'),
    onset_days: '1', symptom_count: '4',
  });
  const [result, setResult] = useState<Prediction>();
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);

  async function submit(event: FormEvent) {
    event.preventDefault();
    setBusy(true);
    setError('');
    try {
      const body = { ...form, onset_days: form.onset_days === '' ? null : Number(form.onset_days), symptom_count: Number(form.symptom_count) };
      setResult((await apiPostJson<{ data: Prediction }>('/surveillance/uc8/predict', body)).data);
    } catch (cause) {
      setResult(undefined);
      setError(cause instanceof Error ? cause.message : String(cause));
    } finally {
      setBusy(false);
    }
  }

  const select = (feature: 'age_group' | 'sex' | 'manufacturer' | 'dose') => <label key={feature}>{FEATURES[feature]}
    <select value={form[feature]} onChange={(e) => setForm({ ...form, [feature]: e.target.value })}>
      {(model.levels[feature] ?? []).slice().sort((a, b) => order(a) - order(b))
        .map((v) => <option key={v} value={v}>{label(feature, v)}</option>)}
    </select>
  </label>;

  return <section className="card surveillance-section uc8-live">
    <div className="uc8-live-head">
      <h2>Dự đoán độ nguy hiểm của ca ghi nhận</h2>
      <span className="muted" title={model.version}>Mô hình {model.version.slice(0, 8)}</span>
    </div>
    <form className="uc8-score-form" onSubmit={(e) => void submit(e)}>
      {GROUPS.map(select)}
      <label>Ngày khởi phát bệnh
        <input type="number" min={0} value={form.onset_days} placeholder="Không rõ"
          onChange={(e) => setForm({ ...form, onset_days: e.target.value })} />
      </label>
      <label><span>Số triệu chứng ghi nhận<Info text={UC8_TERM_INFO} label="Số triệu chứng ghi nhận" /></span>
        <input type="number" min={0} required value={form.symptom_count}
          onChange={(e) => setForm({ ...form, symptom_count: e.target.value })} />
      </label>
      <button type="submit" className="btn-primary" disabled={busy}>{busy ? 'Đang dự đoán…' : 'Dự đoán'}</button>
    </form>
    {error && <p role="alert" className="error">{error}</p>}
    {model.density && <TrainDensity density={model.density} form={form} />}
    {result && <div className="uc8-result" aria-live="polite">
      <h3>Điểm tổng hợp</h3>
      <div className="uc8-result-main">
        <div className="uc8-score"><strong>{fmtPctPts(result.score * 100, 1)}</strong>
          <StatusBadge tone={result.predicted_serious_flag ? 'critical' : 'good'}>
            {result.predicted_serious_flag ? 'Có cờ nghiêm trọng' : 'Không có cờ'}</StatusBadge>
        </div>
        <div className="uc8-gauge" aria-hidden="true">
          <span className={`uc8-gauge-fill${result.predicted_serious_flag ? ' over' : ''}`} style={{ width: `${Math.min(100, result.score * 100)}%` }} />
          <span className="uc8-gauge-threshold" style={{ left: `${result.threshold * 100}%` }}>
            <em>Ngưỡng {fmtPctPts(result.threshold * 100, 1)}</em>
          </span>
        </div>
      </div>
      <Explanation result={result} />
    </div>}
  </section>;
}

export function UC8Live() {
  const response = useApi(() => apiGetJson<{ data: ModelInfo }>('/surveillance/uc8/model'), 'uc8-model');
  if (response.loading) return <p role="status">Đang nạp mô hình…</p>;
  if (response.error) return <p role="alert" className="error">{response.error}</p>;
  const model = response.data?.data;
  return model ? <ScoreForm model={model} /> : null;
}
