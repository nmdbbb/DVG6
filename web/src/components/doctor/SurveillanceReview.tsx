import { useRef, useState, type FormEvent } from 'react';
import { Link } from 'react-router-dom';
import { apiGet, apiPost } from '../../api/client';
import type { components } from '../../api/schema';
import { describeFilters, fmtRange, OUTCOME_LABEL, valueLabel } from '../../lib/exploreLabels';
import { fmtAsOf, fmtInt } from '../../lib/format';
import { symptomLabel } from '../../lib/symptom_vi';
import { useApi } from '../../lib/useApi';
import { signalSummary, type SignalMethod } from './SurveillanceSignals';

type Schemas = components['schemas'];
type Review = Schemas['Review'];
type Status = NonNullable<Review['status']>;
export type ReviewScope = Schemas['ReviewScope'];
export type OnsetBand = NonNullable<ReviewScope['onset_band']>;

export const ONSET_BANDS: OnsetBand[] = ['0', '1', '2', '3-4', '5-7', '8-14', '15-30', '31+'];
const STATUS: Record<Status, string> = {
  new: 'Mới', reviewing: 'Đang rà soát', follow_up: 'Theo dõi tiếp', closed: 'Đã đóng',
};

function scopeText(scope: ReviewScope) {
  return [
    fmtRange(scope.recv_from, scope.recv_to),
    ...describeFilters({
      manufacturer: scope.manufacturer ?? undefined,
      product: scope.product ?? undefined,
      age_group: scope.age_group ?? undefined,
      sex: scope.sex ?? undefined,
      symptom: scope.symptom ? symptomLabel(scope.symptom) : undefined,
      outcome: scope.outcome ?? undefined,
    }),
    scope.vaccine_type && `Loại vắc xin ${valueLabel('vaccine_type', scope.vaccine_type)}`,
    scope.dose_series && valueLabel('dose_series', scope.dose_series),
    scope.lot && `Mã lô ${scope.lot}`,
    scope.state_code && `Bang hoặc lãnh thổ ${valueLabel('state_code', scope.state_code)}`,
    scope.severity && (scope.severity === 'serious' ? 'Có cờ nghiêm trọng' : 'Không có cờ nghiêm trọng'),
    scope.recovery && `Hồi phục ${({ Y: 'có ghi nhận', N: 'chưa hồi phục', UNKNOWN: 'chưa rõ' })[scope.recovery]}`,
    scope.exclude_product && `Sản phẩm khác, loại báo cáo có ${scope.exclude_product}`,
    scope.co_symptom && `Đồng báo cáo ${symptomLabel(scope.co_symptom)}`,
    scope.onset_band && `Khởi phát ${scope.onset_band} ngày`,
    scope.cluster_id && `Mã cụm triệu chứng ${scope.cluster_id}`,
    scope.uc8_version && `Kết cục nghiêm trọng UC8 · ${scope.uc8_version}`,
  ].filter(Boolean).join(' · ');
}

function scopeLink(scope: ReviewScope) {
  const query = new URLSearchParams({ view: 'reports' });
  if (scope.uc8_version) {
    query.set('report_origin', 'analysis');
    query.set('eda', 'UC8');
  }
  Object.entries(scope).forEach(([key, value]) => {
    if (value != null) query.set(key, value);
  });
  return { pathname: '/doctor', search: query.toString() };
}

export function SurveillanceInsights({ scope }: { scope: ReviewScope }) {
  const result = useApi(
    () => apiGet('/surveillance/insights', { query: scope }),
    `insights:${JSON.stringify(scope)}`,
  );
  const data = result.data?.data;
  if (result.loading) return <p role="status">Đang tải phân tích khởi phát và đồng báo cáo…</p>;
  if (result.error || !data) return <p className="error" role="alert">{result.error ?? 'Chưa có dữ liệu.'}</p>;

  return (
    <div className="surveillance-detail-grid">
      <section className="card surveillance-section">
        <h2>Thời gian từ tiêm đến khởi phát</h2>
        <p><strong>{fmtInt(data.valid_onset_reports)} / {fmtInt(data.reports)}</strong> báo cáo có mốc hợp lệ.</p>
        <p className="muted">Mốc ở cấp báo cáo. Chọn khoảng ngày để mở các báo cáo tương ứng.</p>
        <ul className="surveillance-outcomes">{data.onset.map(({ band, reports }) => (
          <li key={band}>
            <span>{band} ngày</span>
            <meter aria-hidden="true" min={0} max={Math.max(1, ...data.onset.map((b) => b.reports))} value={reports} />
            <Link to={scopeLink({ ...scope, onset_band: band })} aria-label={`${band} ngày, ${fmtInt(reports)} báo cáo`}>{fmtInt(reports)}</Link>
          </li>
        ))}</ul>
      </section>
      <section className="card surveillance-section">
        <h2>Triệu chứng đồng báo cáo</h2>
        {!scope.symptom ? <p className="muted">Chọn một biến cố để xem các triệu chứng được ghi cùng.</p> :
          <p className="muted">Tính trong {fmtInt(data.reports)} báo cáo ghi nhận {symptomLabel(scope.symptom)}.</p>}
        {scope.symptom && !data.co_reports.length && <p>Chưa có triệu chứng đồng báo cáo trong nhóm này.</p>}
        <ul className="review-pairs">{data.co_reports.map((row) => (
          <li key={row.symptom}>
            <span>{symptomLabel(row.symptom)}</span>
            <Link to={scopeLink({ ...scope, co_symptom: row.symptom })}
              aria-label={`${symptomLabel(row.symptom)}, ${fmtInt(row.reports)} báo cáo`}>
              {fmtInt(row.reports)} / {fmtInt(data.reports)}
            </Link>
          </li>
        ))}</ul>
      </section>
    </div>
  );
}

function ReviewForm({
  review, submitLabel, onSave,
}: {
  review?: Review;
  submitLabel: string;
  onSave: (form: { title: string; note: string; status: Status }) => Promise<void>;
}) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  async function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    const data = new FormData(e.currentTarget);
    setBusy(true);
    setError('');
    try {
      await onSave({ title: String(data.get('title')), note: String(data.get('note')), status: data.get('status') as Status });
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Không lưu được hồ sơ.');
    } finally {
      setBusy(false);
    }
  }
  return (
    <form className="surveillance-review-form" onSubmit={submit}>
      <label>Tiêu đề<input name="title" required maxLength={180} defaultValue={review?.title} /></label>
      <label>Nhận định và bước tiếp theo<textarea name="note" rows={3} maxLength={10000} defaultValue={review?.note} /></label>
      <label>Trạng thái<select name="status" defaultValue={review?.status ?? 'new'}>
        {Object.entries(STATUS).map(([value, label]) => <option key={value} value={value}>{label}</option>)}
      </select></label>
      {error && <p role="alert" className="error">{error}</p>}
      <button className="btn-primary" disabled={busy} type="submit">{busy ? 'Đang lưu…' : submitLabel}</button>
    </form>
  );
}

export function CreateReview({ scope, keys, signalId, signalMethod, onCreated }: { scope: ReviewScope; keys: number[]; signalId?: string; signalMethod: SignalMethod; onCreated: () => void }) {
  const id = useRef<string>();
  return (
    <details className="surveillance-create">
      <summary>{signalId ? 'Lập hồ sơ từ tín hiệu' : scope.cluster_id ? 'Lập hồ sơ từ cụm triệu chứng' : scope.uc8_version ? 'Lập hồ sơ từ UC8' : 'Lập hồ sơ rà soát'} · {fmtInt(keys.length)} báo cáo đã chọn</summary>
      {signalId && <p className="muted">Hồ sơ sẽ lưu hai kỳ, số đếm và quy tắc đã đánh dấu nhóm này.</p>}
      <p className="muted">{scopeText(scope)}</p>
      <ReviewForm submitLabel="Lưu hồ sơ" onSave={async (form) => {
        id.current ??= crypto.randomUUID();
        await apiPost('/surveillance/reviews', { id: id.current, ...form, scope, report_keys: keys, signal_id: signalId, signal_method: signalMethod });
        onCreated();
      }} />
    </details>
  );
}

function downloadReview(review: Review, html = false) {
  const evidence = review.evidence;
  const context = [
    STATUS[review.status ?? 'new'], scopeText(review.scope),
    `Số báo cáo khi lưu: ${fmtInt(review.reports)}`,
    `Phiên bản bảng VAERS: ${review.warehouse_version}`,
    `Mốc nạp kho: ${review.warehouse_as_of ? fmtAsOf(review.warehouse_as_of) : 'Chưa có'}`,
    ...(review.signal ? [`Tín hiệu khi lưu: ${signalSummary(review.signal)}`, `Quy tắc: ${review.signal.rule.version}`] : []),
    `Mã VAERS đã chọn: ${review.report_keys?.join(', ') || 'Chưa chọn'}`,
  ];
  const weekly = evidence?.weeks.map(({ start, end, reports }) => [fmtRange(start, end), fmtInt(reports)]) ?? [];
  const outcomes = evidence?.outcomes.map(({ outcome, reports }) => [OUTCOME_LABEL[outcome], `${fmtInt(reports)} / ${fmtInt(evidence.reports)}`]) ?? [];
  const caveat = 'Số liệu báo cáo VAERS Hoa Kỳ. Mẫu số là số báo cáo. Tóm tắt rà soát không xác lập quan hệ nhân quả.';
  const escape = (v: string) => v.replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[c] ?? c);
  const table = (heading: string, label: string, value: string, rows: string[][]) =>
    `<h2>${escape(heading)}</h2><table><thead><tr><th>${escape(label)}</th><th>${escape(value)}</th></tr></thead><tbody>${
      rows.map((row) => `<tr>${row.map((item) => `<td>${escape(item)}</td>`).join('')}</tr>`).join('')}</tbody></table>`;
  const content = html ? `<!doctype html><html lang="vi"><meta charset="utf-8"><title>${escape(review.title)}</title>
    <style>body{font:15px/1.5 system-ui,sans-serif;margin:36px auto;padding:0 20px;max-width:820px}table{border-collapse:collapse;width:100%}td,th{border:1px solid #bbc3cd;padding:6px;text-align:left}pre{font:inherit;white-space:pre-wrap;overflow-wrap:anywhere}@media print{body{margin:0}tr{break-inside:avoid}}</style>
    <h1>${escape(review.title)}</h1><p>Báo cáo rà soát biến cố sau tiêm</p><ul>${context.map((line) => `<li>${escape(line)}</li>`).join('')}</ul>
    <h2>Nhận định và bước tiếp theo</h2><pre>${escape(review.note ?? '')}</pre>
    ${evidence ? table('Số liệu lưu lúc lập hồ sơ', 'Tuần nhận báo cáo', 'Số báo cáo', weekly)
      + table('Kết cục ghi nhận', 'Kết cục', 'Số báo cáo / tổng nhóm', outcomes)
      : '<p>Hồ sơ này được tạo trước khi có chức năng lưu bảng bằng chứng.</p>'}
    <p>${escape(caveat)}</p></html>`
    : [review.title, ...context, '', review.note ?? '', '',
       ...weekly.map((row) => row.join(' · ')), ...outcomes.map((row) => row.join(' · ')), caveat].join('\n');
  const url = URL.createObjectURL(new Blob([content], { type: html ? 'text/html;charset=utf-8' : 'text/plain;charset=utf-8' }));
  const anchor = document.createElement('a');
  anchor.href = url;
  anchor.download = `ho-so-vaers-${review.id}.${html ? 'html' : 'txt'}`;
  anchor.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

function SavedEvidence({ evidence }: { evidence: NonNullable<Review['evidence']> }) {
  return (
    <details className="surveillance-create">
      <summary>Bảng bằng chứng lúc lưu</summary>
      <div className="surveillance-table-scroll"><table>
        <thead><tr><th scope="col">Tuần nhận báo cáo</th><th scope="col">Số báo cáo</th></tr></thead>
        <tbody>{evidence.weeks.map((w) => (
          <tr key={w.start}><th scope="row">{fmtRange(w.start, w.end)}</th><td>{fmtInt(w.reports)}</td></tr>
        ))}</tbody>
      </table></div>
      <ul className="review-pairs">{evidence.outcomes.map((row) => (
        <li key={row.outcome}><span>{OUTCOME_LABEL[row.outcome]}</span><span>{fmtInt(row.reports)} / {fmtInt(evidence.reports)}</span></li>
      ))}</ul>
    </details>
  );
}

export function SavedReviews({ activeOnly, onActiveChange, reportsLink, signalsLink }: {
  activeOnly: boolean;
  onActiveChange: (value: boolean) => void;
  reportsLink: ReturnType<typeof scopeLink>;
  signalsLink: ReturnType<typeof scopeLink>;
}) {
  const [offset, setOffset] = useState(0);
  const [version, setVersion] = useState(0);
  const [editing, setEditing] = useState<string>();
  const result = useApi(() => apiGet('/surveillance/reviews', { query: { offset, active: activeOnly } }), `reviews:${offset}:${version}:${activeOnly}`);
  const reviews = result.data?.data ?? [];
  return (
    <section className="card surveillance-section">
      <div className="surveillance-section-head dossier-head">
        <h2>Hồ sơ rà soát</h2>
        <label className="eda-selector dossier-filter">
          <input type="checkbox" checked={activeOnly} onChange={(event) => onActiveChange(event.target.checked)} />
          Đang xử lý
        </label>
      </div>
      {result.loading ? <p role="status">Đang tải hồ sơ…</p> : result.error ? <p className="error" role="alert">{result.error}</p> : <>
        {reviews.length === 0 && (offset > 0 ? <p>Trang này chưa có hồ sơ.</p> :
          <div className="review-empty">
            <h3>{activeOnly ? 'Chưa có hồ sơ đang xử lý' : 'Chưa có hồ sơ rà soát'}</h3>
            <p className="muted">{activeOnly ? 'Xem tất cả để tìm hồ sơ mới hoặc đã đóng.' :
              'Chọn một tín hiệu hoặc mở danh sách báo cáo VAERS. Sau khi chọn các báo cáo cần giữ, bấm Lập hồ sơ rà soát.'}</p>
            <div className="surveillance-actions">
              {activeOnly ? <button type="button" className="btn-primary" onClick={() => onActiveChange(false)}>Xem tất cả hồ sơ</button> :
                <><Link className="btn-primary" to={signalsLink}>Xem tín hiệu</Link>
                  <Link className="btn-ghost" to={reportsLink}>Mở báo cáo VAERS</Link></>}
            </div>
          </div>)}
        {reviews.slice(0, 20).map((r) => (
          <article key={r.id} className="saved-review">
            <div className="surveillance-section-head dossier-head">
              <h3>{r.title}</h3><span className="dossier-status">{STATUS[r.status ?? 'new']}</span>
            </div>
            <p className="muted">{fmtInt(r.reports)} báo cáo khi lưu · Cập nhật {fmtAsOf(r.updated_at)}</p>
            <p className="muted">{scopeText(r.scope)}</p>
            {r.signal && <p><strong>Tín hiệu lúc lưu</strong> · {signalSummary(r.signal)}</p>}
            <details className="eda-details eda-method">
              <summary>Mã báo cáo và mốc dữ liệu</summary>
              <p>{r.report_keys?.join(', ') || 'Chưa chọn mã báo cáo.'}</p>
              <p className="muted">Phiên bản kho {r.warehouse_version}{r.warehouse_as_of ? ` · Mốc nạp ${fmtAsOf(r.warehouse_as_of)}` : ''}</p>
              {r.signal && <p className="muted">Quy tắc {r.signal.rule.version}</p>}
            </details>
            {r.note && <p className="review-note">{r.note}</p>}
            {r.evidence && <SavedEvidence evidence={r.evidence} />}
            <div className="surveillance-tabs">
              <Link className="btn-ghost" to={scopeLink(r.scope)}>Mở lại phạm vi</Link>
              <button className="btn-ghost" type="button" onClick={() => setEditing(editing === r.id ? undefined : r.id)}>
                {editing === r.id ? 'Đóng chỉnh sửa' : 'Sửa hồ sơ'}
              </button>
              <button className="btn-ghost" type="button" onClick={() => downloadReview(r)}>Tải tóm tắt</button>
              <button className="btn-ghost" type="button" onClick={() => downloadReview(r, true)}>Tải báo cáo bàn giao</button>
            </div>
            {editing === r.id && <ReviewForm key={r.revision} review={r} submitLabel="Lưu cập nhật" onSave={async (form) => {
              await apiPost('/surveillance/reviews/update', { id: r.id, revision: r.revision, ...form });
              setEditing(undefined);
              setVersion((v) => v + 1);
            }} />}
          </article>
        ))}
        <nav className="surveillance-pagination" aria-label="Phân trang hồ sơ">
          {offset > 0 && <button className="btn-ghost" onClick={() => setOffset(offset - 20)}>Trang trước</button>}
          {reviews.length > 20 && <button className="btn-ghost" onClick={() => setOffset(offset + 20)}>Trang sau</button>}
        </nav>
      </>}
    </section>
  );
}
