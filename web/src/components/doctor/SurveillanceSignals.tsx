import { useState } from 'react';
import { Link } from 'react-router-dom';
import { apiPost } from '../../api/client';
import type { components } from '../../api/schema';
import type { SharedQuery } from '../../lib/exploreFilters';
import { fmtPctPts, fmtRange, valueLabel } from '../../lib/exploreLabels';
import { fmtInt } from '../../lib/format';
import { symptomDisplayName, symptomLabel } from '../../lib/symptom_vi';

type SignalList = components['schemas']['SignalList'];
export type SignalEvidence = components['schemas']['SignalEvidence'];
export type SignalMethod = NonNullable<SignalEvidence['method']>;
type SignalStatus = NonNullable<SignalEvidence['status']>;

const STATUS: Record<SignalStatus, string> = {
  new: 'Mới', reviewing: 'Đang rà soát', follow_up: 'Theo dõi tiếp', closed: 'Đã xử lý',
};
const number = (value: number | null | undefined) => value == null ? '—' :
  value.toLocaleString('vi-VN', { maximumFractionDigits: 2 });

function periodLabel(period: SignalEvidence['current']) {
  return fmtRange(period.start, period.end);
}

export function signalSummary(signal: SignalEvidence) {
  const event = symptomLabel(signal.symptom);
  if (signal.method === 'disproportionality') {
    return `${event} · ${signal.product ? valueLabel('product', signal.product) : 'Sản phẩm đã chọn'} trong ${periodLabel(signal.current)}: ${fmtInt(signal.observed)}/${fmtInt(signal.observed_total)}; nhóm sản phẩm khác: ${fmtInt(signal.reference_count)}/${fmtInt(signal.reference_total)}. PRR ${number(signal.prr)}, ROR ${number(signal.ror)} (KTC 95% ${number(signal.ror_low)}–${number(signal.ror_high)}).`;
  }
  return `${event} · ${periodLabel(signal.current)}: ${fmtInt(signal.observed)} báo cáo; kỳ đối chiếu ${periodLabel(signal.reference)}: ${fmtInt(signal.reference_count)} báo cáo.`;
}

function signalScope(query: SharedQuery, signal: SignalEvidence) {
  return { ...query, recv_from: signal.current.start, recv_to: signal.current.end, symptom: signal.symptom };
}

function drillLink(query: SharedQuery, signal: SignalEvidence, observed: boolean) {
  const dates = observed ? signal.current : signal.reference;
  const scope: SharedQuery = { ...signalScope(query, signal), recv_from: dates.start, recv_to: dates.end };
  if (!observed && signal.method === 'disproportionality') {
    scope.exclude_product = scope.product;
    delete scope.product;
  }
  const search = new URLSearchParams({ view: 'reports', report_origin: 'signals' });
  Object.entries(scope).forEach(([key, value]) => { if (value) search.set(key, value); });
  if (observed) search.set('signal_id', signal.id);
  if (signal.method === 'disproportionality') search.set('signal_method', signal.method);
  return { pathname: '/doctor', search: search.toString() };
}

function StatusPicker({ signal, query, onChange }: { signal: SignalEvidence; query: SharedQuery; onChange: () => void }) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  async function save(status: SignalStatus) {
    setBusy(true);
    setError('');
    try {
      await apiPost('/surveillance/signal-status', {
        id: signal.id, scope: signalScope(query, signal), method: signal.method ?? 'temporal', status,
      });
      onChange();
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Không lưu được trạng thái.');
    } finally { setBusy(false); }
  }
  return <>
    <select className="signal-status" aria-label={`Trạng thái của ${symptomLabel(signal.symptom)}`} value={signal.status ?? 'new'}
      disabled={busy} onChange={(event) => { void save(event.target.value as SignalStatus); }}>
      {Object.entries(STATUS).map(([value, label]) => <option key={value} value={value}>{label}</option>)}
    </select>
    {error && <p className="error" role="alert">{error}</p>}
  </>;
}

function SignalMeasure({ query, signal, observed }: { query: SharedQuery; signal: SignalEvidence; observed: boolean }) {
  const count = observed ? signal.observed : signal.reference_count;
  const total = observed ? signal.observed_total : signal.reference_total;
  const period = observed ? 'kỳ quan sát' : 'kỳ đối chiếu';
  return <div className={`signal-measure${observed ? ' signal-measure-current' : ''}`}>
    <Link to={drillLink(query, signal, observed)} aria-label={`Mở ${period} cho ${symptomLabel(signal.symptom)}`}>{fmtInt(count)}</Link>
    {!!total && <small>{fmtPctPts(100 * count / total, 2)} của {fmtInt(total)} báo cáo</small>}
  </div>;
}

function ChangeSummary({ signal, ratio }: { signal: SignalEvidence; ratio: boolean }) {
  if (ratio) return <div className="signal-change">
    <strong>PRR {number(signal.prr)} · ROR {number(signal.ror)}</strong>
    <small>KTC 95% của ROR {number(signal.ror_low)}–{number(signal.ror_high)}</small>
  </div>;
  const bump = signal.observed - signal.reference_count;
  return <div className="signal-change">
    <strong className="signal-delta">+{fmtInt(bump)} báo cáo</strong>
    {signal.reference_count > 0 && <small>+{fmtPctPts(100 * bump / signal.reference_count)} so với kỳ trước</small>}
  </div>;
}

function analysisLink(query: SharedQuery, signal: SignalEvidence) {
  const params = new URLSearchParams({ view: 'analysis', eda: 'A12', eda_group: 'product' });
  for (const [key, value] of Object.entries(signalScope(query, signal))) if (value) params.set(key, value);
  return { pathname: '/doctor', search: params.toString() };
}

export function SignalPanel({ data, query, resetDates, method, onMethod, canUpdate, refresh, defaultWindow }: {
  data?: SignalList;
  query: SharedQuery;
  resetDates: () => void;
  method: SignalMethod;
  onMethod: (value: SignalMethod) => void;
  canUpdate: boolean;
  defaultWindow?: boolean;
  refresh: () => void;
}) {
  const isRatio = method === 'disproportionality';
  const rule = data?.rule;
  const increase = rule ? fmtPctPts(100 * (rule.min_ratio - 1), 0) : '';
  return (
    <section className="card surveillance-section signal-panel">
      <div className="surveillance-section-head">
        <div>
          <h2>{isRatio ? 'Mất cân đối báo cáo' : 'Biến cố có số báo cáo tăng'}</h2>
          {data?.covered && <p role="status" className="scope-count">
            {fmtInt(data.total)} tín hiệu{data.total > data.signals.length ? ` · ${fmtInt(data.signals.length)} đang hiển thị` : ''}
          </p>}
        </div>
        <label className="doctor-field"><span>Cách sàng lọc</span>
          <select value={method} onChange={(e) => onMethod(e.target.value as SignalMethod)}>
            <option value="temporal">Tăng số báo cáo theo kỳ</option>
            <option value="disproportionality">Mất cân đối (ROR/PRR)</option>
          </select>
        </label>
      </div>
      {data?.current && data.reference && <dl className="signal-periods">
        <div><dt>{isRatio ? 'Sản phẩm đang xem' : defaultWindow ? 'Kỳ đang xem · 28 ngày cuối' : 'Kỳ đang xem'}</dt>
          <dd>{isRatio && query.product ? `${valueLabel('product', query.product)} · ` : ''}{periodLabel(data.current)}</dd></div>
        <div><dt>{isRatio ? 'Nhóm đối chiếu' : 'Kỳ trước'}</dt>
          <dd>{isRatio ? 'Sản phẩm khác trong cùng kỳ' : periodLabel(data.reference)}</dd></div>
      </dl>}
      {data && (!data.covered ? <p>{data.reason ?? 'Thiếu dữ liệu kỳ trước. Hãy chọn khoảng ngày ngắn hơn.'}</p> :
        data.total === 0 ? <p>Chưa có tín hiệu đạt ngưỡng trong phạm vi này.</p> : (
          <div className="surveillance-table-scroll signal-table">
            <table>
              <thead><tr><th scope="col">Biến cố</th><th scope="col">{isRatio ? 'Sản phẩm đã chọn' : 'Kỳ đang xem'}</th>
                <th scope="col">{isRatio ? 'Sản phẩm khác' : 'Kỳ trước'}</th>
                <th scope="col">{isRatio ? 'Chỉ số sàng lọc' : 'Mức tăng'}</th>{canUpdate && <th scope="col">Trạng thái</th>}</tr></thead>
              <tbody>{data.signals.map((signal) => {
                const name = symptomDisplayName(signal.symptom);
                return <tr key={signal.id}>
                  <th scope="row" className="signal-term">
                    <strong>{name}</strong>
                    {name !== signal.symptom && <small>{signal.symptom}</small>}
                    <Link to={analysisLink(query, signal)}>Xem theo sản phẩm</Link>
                  </th>
                  <td><SignalMeasure query={query} signal={signal} observed /></td>
                  <td><SignalMeasure query={query} signal={signal} observed={false} /></td>
                  <td><ChangeSummary signal={signal} ratio={isRatio} /></td>
                  {canUpdate && <td><StatusPicker signal={signal} query={query} onChange={refresh} /></td>}
                </tr>;
              })}</tbody>
            </table>
          </div>
        ))}
      <div className="signal-footer">
        {rule && <details className="eda-details">
          <summary>Điều kiện đánh dấu</summary>
          {isRatio ? <>
            <p>Tối thiểu {rule.min_observed} báo cáo có biến cố, PRR ≥ {number(rule.min_ratio)} và cận dưới KTC 95% của ROR &gt; 1. Cả bốn ô của bảng 2 × 2 phải có dữ liệu.</p>
            <p>Nhóm đối chiếu gồm báo cáo có sản phẩm khác và loại các báo cáo đã ghi sản phẩm đang xem.</p>
          </> : <p>Cần tối thiểu {rule.min_observed} báo cáo trong kỳ đang xem, {rule.min_reference} trong kỳ trước, tăng ít nhất {rule.min_increase} báo cáo và {increase}.</p>}
          <p className="muted">Đếm mã VAERS duy nhất, loại “No adverse event” và “Immunisation”. Ngưỡng thử nghiệm · {rule.version}.</p>
        </details>}
        {(query.recv_from || query.recv_to) && <button className="btn-ghost" type="button" onClick={resetDates}>Xem 28 ngày cuối</button>}
      </div>
    </section>
  );
}
