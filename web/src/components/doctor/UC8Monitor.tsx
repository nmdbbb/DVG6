import { useState } from 'react';
import { apiGet, apiPost } from '../../api/client';
import type { components } from '../../api/schema';
import { fmtDay, fmtMonth, fmtPctPts, fmtRange, valueLabel } from '../../lib/exploreLabels';
import { fmtAsOf, fmtInt } from '../../lib/format';
import { UC8_OUTCOME_LABEL, UC8_REQUEST_STATUS } from '../../lib/uc8Labels';
import { useApi } from '../../lib/useApi';
import { Chart, axisStyle } from '../Chart';
import type { PageQuery } from '../explore/context';
import { VaersReportPreview } from './VaersReportDetails';

type Monitor = components['schemas']['UC8Monitoring'];
type Shift = components['schemas']['UC8Shift'];

const FEATURES = {
  age_group: 'Nhóm tuổi', sex: 'Giới tính', manufacturer: 'Hãng vắc xin', dose: 'Liều ghi nhận',
  onset_group: 'Ngày từ tiêm đến khởi phát', symptom_group: 'Số thuật ngữ triệu chứng',
} as const;

function ratio(n: number, total: number) {
  return total ? 100 * n / total : null;
}

function decimal(value: number | null) {
  return value == null ? '—' : value.toLocaleString('vi-VN', { minimumFractionDigits: 3, maximumFractionDigits: 3 });
}

function levelName(feature: Shift['feature'], level: string) {
  if (level === 'UNKNOWN') return 'Không rõ';
  if (level === 'MULTIPLE') return 'Nhiều giá trị';
  return feature === 'age_group' || feature === 'sex' || feature === 'manufacturer' ? valueLabel(feature, level) : level;
}

function Monthly({ data }: { data: Monitor }) {
  const maxRate = Math.max(...data.months.flatMap((row) => [
    ratio(row.observed, row.reports) ?? 0, ratio(row.predicted, row.reports) ?? 0,
  ]));
  const chartMax = Math.min(100, Math.max(5, Math.ceil(maxRate / 5) * 5));
  return <>
    <h4>Cờ VAERS ghi nhận và cờ model theo tháng nhận</h4>
    <p className="muted">Hai cột dùng cùng mẫu số báo cáo sau lọc. Chỉ số kiểm định chỉ tính từ báo cáo thuộc tập test theo thời gian.</p>
    <Chart height={280} ariaLabel="Tỷ trọng cờ VAERS và cờ model theo tháng"
      option={(t) => ({
        grid: { top: 35, left: 52, right: 20, bottom: 46 },
        legend: { textStyle: { color: t.textSecondary, fontSize: 11 } },
        xAxis: { type: 'category', data: data.months.map((row) => fmtMonth(row.month)), ...axisStyle(t) },
        yAxis: { type: 'value', min: 0, max: chartMax, name: '% báo cáo', ...axisStyle(t) },
        tooltip: { trigger: 'axis', valueFormatter: (value: number) => fmtPctPts(value) },
        series: [
          { name: 'Cờ ghi trong VAERS', type: 'bar', barMaxWidth: 32, itemStyle: { color: t.series1 },
            data: data.months.map((row) => ratio(row.observed, row.reports)) },
          { name: 'Cờ do model dự đoán', type: 'bar', barMaxWidth: 32, itemStyle: { color: t.series3 },
            data: data.months.map((row) => ratio(row.predicted, row.reports)) },
        ],
      })} />
    <div className="surveillance-table-scroll"><table className="uc8-table uc8-monitor-table" aria-label="Hiệu suất UC8 theo tháng">
      <thead><tr><th>Tháng nhận</th><th>Cờ VAERS / Tổng</th><th>Cờ model / Tổng</th><th>Số báo cáo test</th>
        <th>AP test</th><th>Precision test</th><th>Recall test</th><th>Brier test</th></tr></thead>
      <tbody>{data.months.map((row) => <tr key={row.month}>
        <th scope="row">{fmtMonth(row.month)}</th>
        <td>{fmtInt(row.observed)} / {fmtInt(row.reports)}</td><td>{fmtInt(row.predicted)} / {fmtInt(row.reports)}</td>
        <td>{fmtInt(row.test_reports)}</td><td>{decimal(row.test_ap)}</td>
        <td>{fmtPctPts(row.test_precision == null ? null : 100 * row.test_precision)}</td>
        <td>{fmtPctPts(row.test_recall == null ? null : 100 * row.test_recall)}</td><td>{decimal(row.test_brier)}</td>
      </tr>)}</tbody>
    </table></div>
  </>;
}

function Contributors({ query, version, feature, value }: {
  query: PageQuery; version: string; feature: Shift['feature']; value: string;
}) {
  const [page, setPage] = useState(1);
  const response = useApi(() => apiGet('/surveillance/uc8/monitoring/contributors', {
    query: { ...query, version, feature, value, page },
  }), JSON.stringify([query, version, feature, value, page]));
  if (response.loading) return <p role="status">Đang lấy báo cáo liên quan…</p>;
  if (response.error) return <p className="error" role="alert">{response.error}</p>;
  const data = response.data?.data;
  if (!data) return null;
  return <section className="uc8-monitor-box">
    <h4>{levelName(feature, value)} · {fmtInt(data.total)} báo cáo trong kỳ đang xem</h4>
    <div className="surveillance-reports">{data.reports.map((row) => <div key={row.report_key}>
      <p className="muted">{fmtDay(row.received)} · {row.flags.map((flag) => UC8_OUTCOME_LABEL[flag]).join(', ') || 'Chưa ghi cờ nghiêm trọng'}</p>
      <p className="muted">Model {row.predicted ? 'xếp trên ngưỡng' : 'xếp dưới ngưỡng'} · Điểm {fmtPctPts(100 * row.score)}</p>
      <VaersReportPreview reportKey={row.report_key} />
    </div>)}</div>
    {data.total > 25 && <div className="surveillance-pagination">
      <button className="btn-ghost" type="button" disabled={page === 1} onClick={() => setPage(page - 1)}>Trang trước</button>
      <span>Trang {page} / {Math.ceil(data.total / 25)}</span>
      <button className="btn-ghost" type="button" disabled={page * 25 >= data.total} onClick={() => setPage(page + 1)}>Trang sau</button>
    </div>}
  </section>;
}

function Drift({ data, query }: { data: Monitor; query: PageQuery }) {
  const [feature, setFeature] = useState<Shift['feature']>('age_group');
  const [level, setLevel] = useState<string>();
  const shift = data.shifts.find((row) => row.feature === feature);
  return <>
    <div className="uc8-head"><div><h4>Thay đổi phân phối đầu vào</h4>
      <p className="muted">Mốc tham chiếu là kỳ huấn luyện {fmtRange(data.baseline.start, data.baseline.end)} · {fmtInt(data.baseline.reports)} báo cáo khớp lọc.</p></div>
      <label className="uc8-choice">Đặc trưng
        <select value={feature} onChange={(event) => { setFeature(event.target.value as Shift['feature']); setLevel(undefined); }}>
          {data.shifts.map((row) => <option key={row.feature} value={row.feature}>{FEATURES[row.feature]} · JS {decimal(row.divergence)}</option>)}
        </select>
      </label>
    </div>
    <p className="muted">Jensen–Shannon càng gần 0 thì hai phân phối càng giống nhau. Chỉ số mô tả thay đổi đầu vào.</p>
    {shift && <div className="surveillance-table-scroll"><table className="uc8-table" aria-label="Phân phối đặc trưng UC8">
      <thead><tr><th>Giá trị</th><th>Kỳ tham chiếu</th><th>Kỳ đang xem</th></tr></thead>
      <tbody>{shift.levels.map(({ label, baseline, current }) => <tr key={label}>
        <th scope="row">{levelName(feature, label)}</th>
        <td>{fmtInt(baseline)} · {fmtPctPts(ratio(baseline, data.baseline.reports))}</td>
        <td>{current ? <button className="btn-ghost" type="button" aria-pressed={level === label}
          onClick={() => setLevel(level === label ? undefined : label)}>
          {fmtInt(current)} · {fmtPctPts(ratio(current, data.current.reports))}
        </button> : '0'}</td>
      </tr>)}</tbody>
    </table></div>}
    {level != null && <Contributors key={`${feature}:${level}`} query={query} version={data.version} feature={feature} value={level} />}
  </>;
}

function CompareMonths({ query }: { query: PageQuery }) {
  const response = useApi(() => apiGet('/surveillance/uc8/monitoring', { query }), JSON.stringify(query));
  if (response.loading) return <p role="status">Đang tải dữ liệu theo dõi UC8…</p>;
  if (response.error) return <p className="error" role="alert">{response.error}</p>;
  const data = response.data?.data;
  if (!data) return null;
  return <>
    <p className="uc8-note">Phiên bản {data.version} · ngưỡng {decimal(data.threshold)} · theo dõi hồi cứu VAERS. Kỳ đang xem {fmtRange(data.current.start, data.current.end)}.</p>
    {data.months.length ? <Monthly data={data} /> : <p className="muted">Phạm vi lọc chưa có báo cáo UC8.</p>}
    <Drift data={data} query={query} />
  </>;
}

export function UC8Monitor({ query }: { query: PageQuery }) {
  const [open, setOpen] = useState(false);
  return <details className="card surveillance-section uc8-disclosure" onToggle={(event) => setOpen(event.currentTarget.open)}>
    <summary>Theo dõi UC8 theo kỳ</summary>
    {open && <CompareMonths query={query} />}
  </details>;
}

export function UC8Requests({ query, version }: { query: PageQuery; version: string }) {
  const [open, setOpen] = useState(false);
  return <details className="card surveillance-section uc8-disclosure" onToggle={(event) => setOpen(event.currentTarget.open)}>
    <summary>Đề xuất huấn luyện lại</summary>
    {open && <RequestForm query={query} version={version} />}
  </details>;
}

function RequestForm({ query, version }: { query: PageQuery; version: string }) {
  const [reason, setReason] = useState('');
  const [status, setStatus] = useState('');
  const [error, setError] = useState('');
  const [saving, setSaving] = useState(false);
  const [round, refresh] = useState(0);
  const history = useApi(() => apiGet('/surveillance/uc8/requests'), String(round));
  return <>
    <p className="muted">Đề xuất lưu kèm phiên bản {version} và bộ lọc kỳ {fmtRange(query.recv_from, query.recv_to)} để quản trị viên xem xét.</p>
    <form className="uc8-request-form" onSubmit={async (event) => {
      event.preventDefault();
      setSaving(true); setError(''); setStatus('');
      try {
        await apiPost('/surveillance/uc8/requests', { id: crypto.randomUUID(), version, scope: query, reason: reason.trim() });
        setStatus('Đã gửi đề xuất.'); setReason(''); refresh((n) => n + 1);
      } catch (e) { setError(e instanceof Error ? e.message : 'Gửi đề xuất thất bại.'); }
      finally { setSaving(false); }
    }}>
      <label>Lý do đề xuất<textarea required maxLength={2000} value={reason} onChange={(event) => setReason(event.target.value)} /></label>
      <button className="btn-primary" type="submit" disabled={saving || !reason.trim()}>Gửi đề xuất</button>
    </form>
    {status && <p role="status">{status}</p>}
    {(error || history.error) && <p role="alert" className="error">{error || history.error}</p>}
    {(history.data?.data ?? []).map((request) => <section className="uc8-monitor-box" key={request.id}>
      <strong>{UC8_REQUEST_STATUS[request.status]}</strong><p>{request.reason}</p>
      <p className="muted">{fmtAsOf(request.requested_at)} · Phiên bản {request.model_version}</p>
      {request.review_note && <p>{request.review_note}</p>}
    </section>)}
  </>;
}
