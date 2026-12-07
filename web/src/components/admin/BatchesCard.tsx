import { useState } from 'react';
import { apiGet, type ApiResponse } from '../../api/client';
import { MODE_LABEL, shortId, STATUS_LABEL } from '../../lib/adminLabels';
import { fmtAsOf, fmtInt } from '../../lib/format';
import { useApi } from '../../lib/useApi';
import { ChartCard } from '../ChartCard';
import { type Column, DataTable } from '../DataTable';
import { Modal } from '../Modal';
import { StatusBadge, type Tone } from '../QualityBadge';

type Row = ApiResponse<'/admin/batches'>['data'][number];

const TONE: Record<string, Tone> = { success: 'good', failed: 'critical', running: 'neutral' };
const statusBadge = (s: string) => <StatusBadge tone={TONE[s] ?? 'neutral'}>{STATUS_LABEL[s] ?? s}</StatusBadge>;

/** Badge trạng thái; lô thất bại đã được nạp lại thành công thì ghi thêm thời điểm đó (lô thất bại vẫn giữ làm lịch sử). */
const statusWithReload = (s: string, reloadedAt: string | null | undefined) => (
  <>
    {statusBadge(s)}
    {s === 'failed' && reloadedAt && <div className="muted">Đã nạp lại thành công lúc {fmtAsOf(reloadedAt)}</div>}
  </>
);

const STOPPED = 'Không ghi nhận (lô dừng giữa chừng)';

function BatchPanel({ id, onClose }: { id: string; onClose: () => void }) {
  const res = useApi(() => apiGet('/admin/batches/{batch_id}', { path: { batch_id: id } }), `admin:batch:${id}`);
  const d = res.data?.data;
  return (
    <Modal title={`Chi tiết lô ${shortId(id)}`} variant="side" onClose={onClose}>
      {res.error && (
        <p className="error" role="alert">
          Không tải được chi tiết lô: {res.error}
        </p>
      )}
      {res.loading && !d && <div className="skeleton" aria-label="Đang tải" />}
      {d && (
        <>
          <dl className="kv">
            <dt>Mã lô</dt>
            <dd>
              <code>{d.batch_id}</code>
            </dd>
            <dt>Nguồn</dt>
            <dd>
              {d.source_name} · {MODE_LABEL[d.source_mode] ?? d.source_mode}
            </dd>
            <dt>Trạng thái</dt>
            <dd>{statusWithReload(d.status, d.reloaded_at)}</dd>
            <dt>Bắt đầu / kết thúc nạp</dt>
            <dd>
              {fmtAsOf(d.started_at)} / {fmtAsOf(d.finished_at)}
              {d.duration_seconds != null && ` (${Math.round(d.duration_seconds)} giây)`}
            </dd>
            <dt>Dòng lấy về</dt>
            <dd>{fmtInt(d.rows_fetched)}</dd>
            <dt>Dòng mới vào raw</dt>
            <dd>{d.new_rows == null && d.status === 'failed' ? STOPPED : fmtInt(d.new_rows)}</dd>
            <dt>Dòng trùng bỏ qua</dt>
            <dd>
              {d.duplicates_skipped == null && d.status === 'failed'
                ? STOPPED
                : `${fmtInt(d.duplicates_skipped)} (đã có trong raw, cùng mã băm nội dung)`}
            </dd>
            <dt>Dung lượng</dt>
            <dd>{d.bytes == null ? '—' : `${fmtInt(d.bytes)} byte`}</dd>
            <dt>Báo cáo trong mart</dt>
            <dd>
              {fmtInt(d.reports_in_mart)} báo cáo giữ lại · {fmtInt(d.duplicates_in_mart)} bị loại do trùng lặp
            </dd>
          </dl>
          {d.error_message && (
            <p className="error" role="alert">
              Lỗi của lô: {d.error_message}
            </p>
          )}
          {d.params && (
            <>
              <h3>Tham số lô</h3>
              <pre className="code-block">{JSON.stringify(d.params, null, 2)}</pre>
            </>
          )}
          <h3>Kiểm tra chất lượng gắn với lô này</h3>
          {d.quality_checks.length === 0 ? (
            <p className="muted">Không có check nào gắn trực tiếp với lô này. Kết quả chung xem ở card cổng chất lượng.</p>
          ) : (
            <ul className="plain-list">
              {d.quality_checks.map((c) => (
                <li key={c.check_name}>
                  <StatusBadge tone={c.passed ? 'good' : c.severity === 'error' ? 'critical' : 'warning'}>
                    {c.passed ? 'Đạt' : c.severity === 'error' ? 'Lỗi' : 'Cảnh báo'}
                  </StatusBadge>{' '}
                  {c.check_name}
                  {c.message && <span className="muted"> — {c.message}</span>}
                </li>
              ))}
            </ul>
          )}
        </>
      )}
    </Modal>
  );
}

export function BatchesCard() {
  const res = useApi(() => apiGet('/admin/batches', { query: { limit: 100 } }), 'admin:batches');
  const [open, setOpen] = useState<string>();
  const rows = res.data?.data ?? [];

  const columns: Column<Row>[] = [
    { key: 'source', header: 'Nguồn', render: (r) => r.source_name, sortValue: (r) => r.source_name },
    { key: 'mode', header: 'Đường nạp', render: (r) => MODE_LABEL[r.source_mode] ?? r.source_mode, sortValue: (r) => r.source_mode },
    { key: 'start', header: 'Bắt đầu nạp', render: (r) => fmtAsOf(r.started_at), sortValue: (r) => r.started_at },
    { key: 'end', header: 'Kết thúc', render: (r) => fmtAsOf(r.finished_at), sortValue: (r) => r.finished_at },
    { key: 'new', header: 'Dòng mới', numeric: true, render: (r) => fmtInt(r.new_rows), sortValue: (r) => r.new_rows },
    {
      key: 'dup',
      header: 'Dòng trùng bỏ qua',
      numeric: true,
      render: (r) => fmtInt(r.duplicates_skipped),
      sortValue: (r) => r.duplicates_skipped,
    },
    { key: 'status', header: 'Trạng thái', render: (r) => statusWithReload(r.status, r.reloaded_at), sortValue: (r) => r.status },
    {
      key: 'detail',
      header: '',
      render: (r) => (
        <button type="button" className="btn-ghost" onClick={() => setOpen(r.batch_id)}>
          Chi tiết
        </button>
      ),
    },
  ];

  return (
    <>
      <ChartCard
        title="Lô nạp dữ liệu"
        subtitle="Mỗi dòng là một lần nạp từ một nguồn. Thời gian ở đây là lúc ta nạp dữ liệu (meta.ingestion_batch), khác ngày VAERS nhận báo cáo (recvdate). Dòng mới: được ghi vào raw. Dòng trùng bỏ qua: đã có trong raw nên không ghi lại."
        n={res.data ? `${fmtInt(rows.length)} lô gần nhất` : undefined}
        meta={res.data?.meta}
        rows={rows}
        csvName="van_hanh_lo_nap.csv"
        state={{ loading: res.loading && !res.data, error: res.error }}
      >
        <DataTable
          rows={rows}
          columns={columns}
          rowKey={(r) => r.batch_id}
          defaultSort={{ key: 'start', dir: 'desc' }}
          pageSize={8}
          empty="Chưa có lô nạp nào. Chạy make ingest."
        />
      </ChartCard>
      {open && <BatchPanel id={open} onClose={() => setOpen(undefined)} />}
    </>
  );
}
