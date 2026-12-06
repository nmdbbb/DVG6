import { useState } from 'react';
import { apiGet } from '../../api/client';
import { fmtRange } from '../../lib/exploreLabels';
import { fmtAsOf, fmtInt } from '../../lib/format';
import { useApi } from '../../lib/useApi';
import type { PageQuery } from '../explore/context';
import { VaersReportPreview } from './VaersReportDetails';

const KIND = { added: 'Vào kỳ', removed: 'Rời kỳ', changed: 'Thay đổi' };
const FIELD: Record<string,string> = { report: 'Hồ sơ chuẩn hóa', symptoms: 'Triệu chứng', vaccines: 'Vắc xin', source_report: 'Dòng VAERSDATA' };

function Comparison({ query }: { query: PageQuery }) {
  const dates = { recv_from: query.recv_from, recv_to: query.recv_to };
  const response = useApi(() => apiGet('/surveillance/publications', { query: dates }), JSON.stringify(dates));
  if (response.loading) return <p role="status">Đang đối chiếu snapshot…</p>;
  if (response.error) return <p className="error" role="alert">{response.error}</p>;
  const data = response.data?.data;
  if (!data) return null;
  const examples = data.examples ?? [];
  return <>
    <p className="muted">Cùng kỳ nhận {fmtRange(query.recv_from, query.recv_to)}, toàn bộ báo cáo trong kho.</p>
    {data.current && <p className="muted">Snapshot hiện có {fmtAsOf(data.current.captured_at)} · Dữ liệu nạp {fmtAsOf(data.current.as_of)} · Quality run {data.current.quality_run.slice(0, 8)}</p>}
    {!data.previous ? <p role="status">Cần hai snapshot đã qua kiểm tra chất lượng để đối chiếu. Hiện có {data.current ? 1 : 0}.</p> : <>
      <p className="muted">Snapshot trước {fmtAsOf(data.previous.captured_at)} · Quality run {data.previous.quality_run.slice(0, 8)}</p>
      <dl className="overview-periods">
        <div><dt>Số báo cáo trước → sau</dt><dd>{fmtInt(data.previous_reports ?? 0)} → {fmtInt(data.current_reports ?? 0)}</dd></div>
        <div><dt>Vào kỳ</dt><dd>{fmtInt(data.added ?? 0)}</dd></div>
        <div><dt>Rời kỳ</dt><dd>{fmtInt(data.removed ?? 0)}</dd></div>
        <div><dt>Đổi nội dung</dt><dd>{fmtInt(data.changed ?? 0)}</dd></div>
      </dl>
      <p className="muted">Chênh lệch số báo cáo bằng số vào kỳ trừ số rời kỳ. Hồ sơ đổi nội dung có thể giữ nguyên số đếm.</p>
      {examples.length > 0 && <div className="surveillance-table-scroll"><table aria-label="Báo cáo đổi giữa các snapshot">
        <thead><tr><th>Báo cáo</th><th>Thay đổi</th><th>Lô nguồn trước → sau</th><th>Mã dòng VAERSDATA trước → sau</th></tr></thead>
        <tbody>{examples.map((row) => <tr key={row.report_key}>
          <th scope="row">{row.kind === 'removed' ? `VAERS ${row.report_key}` : <VaersReportPreview reportKey={row.report_key} />}</th>
          <td>{KIND[row.kind]}{row.fields.length > 0 && <small className="muted"> · {row.fields.map((field) => FIELD[field] ?? field).join(', ')}</small>}</td>
          <td title={`${row.previous_batch ?? '—'} → ${row.current_batch ?? '—'}`}>{row.previous_batch?.slice(0, 8) ?? '—'} → {row.current_batch?.slice(0, 8) ?? '—'}</td>
          <td title={`${row.previous_raw_hash ?? '—'} → ${row.current_raw_hash ?? '—'}`}>{row.previous_raw_hash?.slice(0, 8) ?? '—'} → {row.current_raw_hash?.slice(0, 8) ?? '—'}</td>
        </tr>)}</tbody>
      </table></div>}
      {(data.added ?? 0) + (data.removed ?? 0) + (data.changed ?? 0) > examples.length &&
        <p className="muted">Bảng hiển thị tối đa 25 báo cáo. Số đếm phía trên bao gồm toàn bộ chênh lệch.</p>}
    </>}
  </>;
}

export function PublicationChanges({ query }: { query: PageQuery }) {
  const [open, setOpen] = useState(false);
  return <details className="card surveillance-section overview-comparison" onToggle={(event) => setOpen(event.currentTarget.open)}>
    <summary>Thay đổi giữa các phiên bản kho</summary>
    {open && <Comparison query={query} />}
  </details>;
}
