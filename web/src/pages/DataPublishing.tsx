import { useEffect, useState } from 'react';
import { apiGetJson, apiPostJson } from '../api/client';
import { StatusBadge } from '../components/QualityBadge';
import { fmtDateTime, fmtInt } from '../lib/format';
import { useApi } from '../lib/useApi';

type ReleaseStatus = 'published' | 'revoked' | 'legacy';
type Release = {
  version: string;
  quality_pct: number | string | null;
  status: ReleaseStatus;
  record_count: number;
  quality_run_id: string;
  created_at: string;
  revoked_at: string | null;
  revoked_reason: string | null;
};
type LatestQuality = {
  run_id: string;
  ran_at: string;
  n_checks: number;
  n_passed: number;
  n_error_failed: number;
  n_warning_failed: number;
} | null;
type PublishJob = { status: 'idle' | 'queued' | 'running' | 'success' | 'failed'; version: string | null; started_at: string | null; finished_at: string | null; logs: string[] };
type Payload = { releases: Release[]; latest_quality: LatestQuality; quality_basis: string; publish_job?: PublishJob };
type Envelope<T> = { data: T };

const STATUS: Record<ReleaseStatus, { label: string; tone: 'good' | 'critical' | 'neutral' }> = {
  published: { label: 'Đã xuất', tone: 'good' },
  revoked: { label: 'Đã thu hồi', tone: 'critical' },
  legacy: { label: 'Lỗi thời', tone: 'neutral' },
};

export function DataPublishing() {
  const [refreshKey, setRefreshKey] = useState(0);
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState('');
  const [error, setError] = useState('');
  const state = useApi(
    () => apiGetJson<Envelope<Payload>>('/publishing/releases'),
    `publishing-releases:${refreshKey}`,
  );
  const data = state.data?.data;
  const latest = data?.latest_quality;
  const job = data?.publish_job;
  // Chỉ lần tải đầu mới coi là "đang tải"; các lần làm mới (kể cả hỏi lại 2 giây/lần khi đang phát hành)
  // giữ nguyên bảng cũ cho tới khi có số liệu mới, để bảng không nháy.
  const firstLoad = state.loading && !data;
  const jobActive = job?.status === 'queued' || job?.status === 'running';
  const isBusy = busy || jobActive;
  const canPublish = Boolean(latest && latest.n_checks > 0 && latest.n_error_failed === 0);

  useEffect(() => {
    if (!jobActive) return;
    const timer = window.setInterval(() => setRefreshKey((key) => key + 1), 2000);
    return () => window.clearInterval(timer);
  }, [jobActive]);

  async function publish() {
    setBusy(true);
    setError('');
    setNotice('');
    try {
      const response = await apiPostJson<Envelope<{ version: string }>>('/publishing/releases', {});
      setNotice(`Đã nhận yêu cầu phát hành phiên bản ${response.data.version}.`);
      setRefreshKey((key) => key + 1);
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : String(cause));
    } finally {
      setBusy(false);
    }
  }

  async function revoke(release: Release) {
    const reason = window.prompt(`Nhập lý do thu hồi phiên bản ${release.version}:`);
    if (reason == null) return;
    if (reason.trim().length < 3) {
      setError('Lý do thu hồi cần có ít nhất 3 ký tự.');
      return;
    }
    setBusy(true);
    setError('');
    setNotice('');
    try {
      await apiPostJson<Envelope<{ status: string }>>(
        `/publishing/releases/${encodeURIComponent(release.version)}/revoke`,
        { reason: reason.trim() },
      );
      setNotice(`Đã thu hồi phiên bản ${release.version}.`);
      setRefreshKey((key) => key + 1);
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : String(cause));
    } finally {
      setBusy(false);
    }
  }

  return (
    <>
      <h1>Công bố dữ liệu</h1>
      <p className="lede">Quản lý phiên bản dữ liệu được đưa lên kho dùng chung để bác sĩ tra cứu và xem lịch sử phát hành.</p>

      <section className="card publishing-control">
        <div>
          <h2>Đưa dữ liệu hiện tại lên kho dùng chung</h2>
          <p className="provenance">
            Chỉ phát hành khi lần đánh giá chất lượng gần nhất tồn tại và không có kiểm tra mức lỗi chưa đạt.
          </p>
          {latest ? (
            <p className="card-note">
              Lần đánh giá {latest.run_id} · {fmtDateTime(latest.ran_at)} · {latest.n_passed}/{latest.n_checks} kiểm tra đạt
              {latest.n_warning_failed ? ` · ${latest.n_warning_failed} cảnh báo chưa đạt` : ''}
            </p>
          ) : <p className="card-note warn">Chưa có lần chạy đánh giá chất lượng để làm căn cứ phát hành.</p>}
        </div>
        <button type="button" className="ingestion-submit" disabled={!canPublish || isBusy || firstLoad} onClick={() => void publish()}>
          {isBusy ? 'Đang phát hành…' : 'Phát hành phiên bản mới'}
        </button>
      </section>

      {job && ['queued', 'running', 'failed', 'success'].includes(job.status) && (
        <section className="card publishing-job" aria-live="polite">
          <h2>{job.status === 'queued' ? 'Đang chờ phát hành' : job.status === 'running' ? 'Đang đẩy dữ liệu lên kho phục vụ bác sĩ' : job.status === 'success' ? 'Phát hành thành công' : 'Phát hành thất bại'}</h2>
          {job.version && <p className="provenance">Phiên bản: {job.version}</p>}
          {job.logs.length > 0 && <details><summary>Xem nhật ký lần chạy</summary><pre>{job.logs.join('\n')}</pre></details>}
        </section>
      )}

      <section className="card">
        <header className="card-head">
          <div>
          <h2>Danh sách phiên bản</h2>
            <p className="provenance">Khi phát hành phiên bản mới, phiên bản đang phục vụ sẽ chuyển sang trạng thái lỗi thời.</p>
          </div>
          <button type="button" className="btn-ghost" disabled={state.loading || isBusy} onClick={() => setRefreshKey((key) => key + 1)}>
            Làm mới
          </button>
        </header>

        {firstLoad && <p className="muted">Đang tải danh sách phiên bản…</p>}
        {state.error && <p className="error">Không tải được danh sách phiên bản: {state.error}</p>}
        {error && <p className="error" role="alert">{error}</p>}
        {notice && <p className="card-note" role="status">{notice}</p>}

        {data && !state.error && (
          <div className="publishing-table-wrap">
            <table className="publishing-table">
              <thead>
                <tr><th>Tên phiên bản</th><th>Điểm chất lượng</th><th>Số bản ghi</th><th>Ngày phát hành</th><th>Trạng thái</th><th>Thao tác</th></tr>
              </thead>
              <tbody>
                {(data?.releases ?? []).map((release) => (
                  <tr key={release.version}>
                    <td><strong>{release.version}</strong><div className="muted publishing-sub">Lần đánh giá: {release.quality_run_id}</div></td>
                    <td>{release.quality_pct == null ? '—' : `${Number(release.quality_pct).toFixed(1)}%`}</td>
                    <td>{fmtInt(release.record_count)}</td>
                    <td>{fmtDateTime(release.created_at)}</td>
                    <td><StatusBadge tone={STATUS[release.status].tone}>{STATUS[release.status].label}</StatusBadge></td>
                    <td>
                      {release.status === 'published' ? (
                        <button type="button" className="btn-ghost publishing-revoke" disabled={isBusy} onClick={() => void revoke(release)}>Thu hồi</button>
                      ) : release.revoked_reason ? <span title={release.revoked_reason}>Lý do thu hồi</span> : '—'}
                    </td>
                  </tr>
                ))}
                {!data?.releases.length && <tr><td colSpan={6} className="empty-cell">Chưa có phiên bản nào được phát hành.</td></tr>}
              </tbody>
            </table>
          </div>
        )}
        <p className="card-note publishing-quality-note">
          Điểm chất lượng hiện được tính bằng tỷ lệ kiểm tra đạt trong lần đánh giá gần nhất (số kiểm tra đạt / tổng số kiểm tra). Bộ quy tắc hiện tại chưa lưu danh sách bản ghi vi phạm theo từng kiểm tra, nên chưa thể tính chính xác tỷ lệ bản ghi đồng thời đạt tất cả kiểm tra.
        </p>
      </section>
    </>
  );
}
