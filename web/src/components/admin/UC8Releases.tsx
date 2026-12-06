import { useState } from 'react';
import { apiGet, apiPost, type ApiResponse } from '../../api/client';
import { fmtAsOf } from '../../lib/format';
import { useApi } from '../../lib/useApi';
import { Modal } from '../Modal';

type Action = 'promote' | 'rollback';
type Release = ApiResponse<'/admin/uc8/releases'>['data'];
const LABEL = { promote: 'Đưa vào sử dụng', rollback: 'Khôi phục' };

function ReleaseDialog({ data, action, version, onClose, onDone }: {
  data: Release; action: Action; version: string; onClose: () => void; onDone: () => void;
}) {
  const [note, setNote] = useState('');
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);

  async function submit() {
    setBusy(true);
    setError('');
    try {
      await apiPost('/admin/uc8/releases', {
        action, from_version: data.serving, to_version: version, note: note.trim(),
      });
      onDone();
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Không cập nhật được phiên bản phục vụ.');
      setBusy(false);
    }
  }

  return <Modal title={`${LABEL[action]} UC8 ${version}`} onClose={onClose} busy={busy} footer={
    <button type="button" className="btn-primary" disabled={busy || !note.trim()} onClick={submit}>Xác nhận</button>
  }>
    <p>Đổi phiên bản phục vụ từ <code>{data.serving}</code> sang <code>{version}</code>.</p>
    <label className="modal-field">Lý do<textarea value={note} onChange={(event) => setNote(event.target.value)}
      maxLength={2000} rows={3} disabled={busy} /></label>
    {error && <p className="error" role="alert">{error}</p>}
  </Modal>;
}

export function UC8Releases({ round, onDone }: { round: number; onDone: () => void }) {
  const response = useApi(() => apiGet('/admin/uc8/releases'), `uc8-release:${round}`);
  const [pending, setPending] = useState<{ action: Action; version: string }>();
  const data = response.data?.data;
  return <section className="card surveillance-section">
    <h2>Phiên bản UC8 đang phục vụ</h2>
    {response.loading && <p role="status">Đang đọc phiên bản UC8…</p>}
    {response.error && <p className="error" role="alert">{response.error}</p>}
    {data && <>
      <p><code>{data.serving}</code></p>
      {!data.candidates.length && <p className="muted">Chưa có ứng viên UC8 đăng ký để triển khai.</p>}
      {data.candidates.map((candidate) => <p key={candidate.model_version} className="candidate-actions">
        <code>{candidate.model_version}</code>
        {candidate.approved
          ? <button className="btn-primary" type="button"
              onClick={() => setPending({ action: 'promote', version: candidate.model_version })}>{LABEL.promote}</button>
          : <span className="muted">Cần quyết định duyệt trong danh sách ứng viên.</span>}
      </p>)}
      {data.rollback && <button className="btn-ghost" type="button" onClick={() => setPending({ action: 'rollback', version: data.rollback! })}>
        Khôi phục phiên bản {data.rollback}
      </button>}
      {data.history.length > 0 && <ul>{data.history.map((entry) => <li key={entry.release_id}>
        {fmtAsOf(entry.acted_at)} · {LABEL[entry.action]} {entry.from_version} → {entry.to_version} · {entry.acted_by} · {entry.note}
      </li>)}</ul>}
      {pending && <ReleaseDialog data={data} {...pending} onClose={() => setPending(undefined)}
        onDone={() => { setPending(undefined); onDone(); }} />}
    </>}
  </section>;
}
