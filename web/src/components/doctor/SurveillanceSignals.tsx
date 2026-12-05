import { useState } from 'react';
import { Link } from 'react-router-dom';
import { apiPost } from '../../api/client';
import type { components } from '../../api/schema';
import type { SharedQuery } from '../../lib/exploreFilters';
import { fmtPctPts, fmtRange } from '../../lib/exploreLabels';
import { fmtInt } from '../../lib/format';
import { symptomLabel } from '../../lib/symptom_vi';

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
    return `${event} · ${signal.product} trong ${periodLabel(signal.current)}: ${fmtInt(signal.observed)}/${fmtInt(signal.observed_total)}; nhóm sản phẩm khác: ${fmtInt(signal.reference_count)}/${fmtInt(signal.reference_total)}. PRR ${number(signal.prr)}, ROR ${number(signal.ror)} (KTC 95% ${number(signal.ror_low)}–${number(signal.ror_high)}).`;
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
    <select aria-label={`Trạng thái của ${symptomLabel(signal.symptom)}`} value={signal.status ?? 'new'}
      disabled={busy} onChange={(event) => { void save(event.target.value as SignalStatus); }}>
      {Object.entries(STATUS).map(([value, label]) => <option key={value} value={value}>{label}</option>)}
    </select>
    {error && <p className="error" role="alert">{error}</p>}
  </>;
}

function temporalReason(signal: SignalEvidence) {
  const before = signal.reference_total ? fmtPctPts(100 * signal.reference_count / signal.reference_total, 2) : '—';
  const after = signal.observed_total ? fmtPctPts(100 * signal.observed / signal.observed_total, 2) : '—';
  return `Tăng ${fmtInt(signal.observed - signal.reference_count)} báo cáo (${fmtPctPts(100 * (signal.observed / signal.reference_count - 1))}). Tỷ trọng ${before} → ${after}.`;
}

function cellLabel(n: number, total: number | null | undefined) {
  return total == null ? fmtInt(n) : `${fmtInt(n)} / ${fmtInt(total)}`;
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
    <section className="card surveillance-section">
      <div className="surveillance-section-head">
        <div>
          <h2>Tín hiệu cần rà soát</h2>
          <p className="muted">Sàng lọc trên báo cáo VAERS để ưu tiên đọc hồ sơ.</p>
        </div>
        <label className="doctor-field"><span>Cách sàng lọc</span>
          <select value={method} onChange={(e) => onMethod(e.target.value as SignalMethod)}>
            <option value="temporal">Tăng số báo cáo theo thời gian</option>
            <option value="disproportionality">Mất cân đối báo cáo (ROR/PRR)</option>
          </select>
        </label>
      </div>
      {(query.recv_from || query.recv_to) && <button className="btn-ghost" type="button" onClick={resetDates}>Về 28 ngày cuối dữ liệu</button>}
      {data?.current && data.reference && <p>
        <strong>Kỳ quan sát</strong> {periodLabel(data.current)} · <strong>{isRatio ? 'Đối chiếu' : 'Kỳ đối chiếu'}</strong>{' '}
        {isRatio ? 'Các sản phẩm khác trong cùng kỳ' : periodLabel(data.reference)}{defaultWindow && ' · 28 ngày cuối dữ liệu'}
      </p>}
      {rule && <details className="surveillance-create">
        <summary>Điều kiện đánh dấu</summary>
        {isRatio ? <>
          <p>Ít nhất {rule.min_observed} báo cáo ghi nhận biến cố với sản phẩm chọn, PRR ≥ {number(rule.min_ratio)} và cận dưới KTC 95% của ROR &gt; 1. Cả bốn ô của bảng 2 × 2 cần có dữ liệu.</p>
          <p className="muted">Mỗi báo cáo ghi sản phẩm chọn chỉ thuộc nhóm quan sát. Nhóm đối chiếu chỉ gồm báo cáo ghi sản phẩm khác và không ghi sản phẩm chọn, theo các điều kiện đang lọc. ROR và PRR đo mất cân đối báo cáo.</p>
        </> : <p>Mỗi thuật ngữ cần ít nhất {rule.min_observed} báo cáo ở kỳ quan sát và {rule.min_reference} ở kỳ liền trước cùng số ngày. Số báo cáo phải tăng ít nhất {rule.min_increase} và {increase}. Hai mẫu số giúp xem quy mô báo cáo của mỗi kỳ.</p>}
        <p className="muted">Đếm mã VAERS duy nhất. Bỏ hai thuật ngữ “No adverse event” và “Immunisation”. Ngưỡng thử nghiệm · {rule.version}.</p>
      </details>}
      {data && (!data.covered ? <p>{data.reason ?? 'Kho chưa bao phủ đủ cả hai kỳ. Chọn khoảng ngày ngắn hơn nằm trong phạm vi dữ liệu.'}</p> :
        data.total === 0 ? <p>Không có thuật ngữ đạt đủ điều kiện đánh dấu trong phạm vi đang xem.</p> : (
          <>
            <p role="status">{fmtInt(data.total)} tín hiệu{data.total > data.signals.length ? ` · Hiển thị ${fmtInt(data.signals.length)} mục đầu` : ''}</p>
            <div className="surveillance-table-scroll"><table>
              <thead><tr><th scope="col">Thuật ngữ VAERS</th><th scope="col">Quan sát</th><th scope="col">Đối chiếu</th>
                <th scope="col">Lý do đánh dấu</th>{canUpdate && <th scope="col">Trạng thái</th>}</tr></thead>
              <tbody>{data.signals.map((signal) => (
                <tr key={signal.id}>
                  <th scope="row">{symptomLabel(signal.symptom)}</th>
                  <td><Link to={drillLink(query, signal, true)} aria-label={`Mở kỳ quan sát cho ${symptomLabel(signal.symptom)}`}>{cellLabel(signal.observed, signal.observed_total)}</Link></td>
                  <td><Link to={drillLink(query, signal, false)} aria-label={`Mở kỳ đối chiếu cho ${symptomLabel(signal.symptom)}`}>{cellLabel(signal.reference_count, signal.reference_total)}</Link></td>
                  <td>{isRatio ? `PRR ${number(signal.prr)} · ROR ${number(signal.ror)} (KTC 95% ${number(signal.ror_low)}–${number(signal.ror_high)})`
                    : temporalReason(signal)}
                    <div><Link to={analysisLink(query, signal)}>Xem theo sản phẩm</Link></div></td>
                  {canUpdate && <td><StatusPicker signal={signal} query={query} onChange={refresh} /></td>}
                </tr>
              ))}</tbody>
            </table></div>
            <p className="muted">Mở nhóm quan sát để chọn báo cáo và lập hồ sơ từ tín hiệu. Mẫu số là tổng báo cáo thuộc từng nhóm.</p>
          </>
        ))}
    </section>
  );
}
