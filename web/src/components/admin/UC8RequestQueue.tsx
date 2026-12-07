import { useState } from 'react';
import { apiGet, apiPost } from '../../api/client';
import { fmtRange } from '../../lib/exploreLabels';
import { fmtAsOf } from '../../lib/format';
import { useApi } from '../../lib/useApi';
import { UC8_REQUEST_STATUS } from '../../lib/uc8Labels';

export function UC8RequestQueue() {
  const [open, setOpen] = useState(false);
  return <details className="card" onToggle={(event) => setOpen(event.currentTarget.open)}>
    <summary>Đề xuất huấn luyện lại UC8</summary>
    {open && <Requests />}
  </details>;
}

function Requests() {
  const [version, refresh] = useState(0);
  const [notes, setNotes] = useState<Record<string, string>>({});
  const [busy, setBusy] = useState<string>();
  const [error, setError] = useState('');
  const response = useApi(() => apiGet('/admin/uc8/requests'), String(version));
  const items = response.data?.data ?? [];
  return <>
    {(error || response.error) && <p className="error" role="alert">{error || response.error}</p>}
    {response.loading && <p role="status">Đang tải đề xuất UC8…</p>}
    {!!response.data && !items.length && <p className="muted">Chưa có đề xuất UC8.</p>}
    {items.map((request) => <article className="candidate" key={request.id}>
      <h3>{UC8_REQUEST_STATUS[request.status]}</h3>
      <p>{request.reason}</p>
      <p className="muted">{request.requested_by} · {fmtAsOf(request.requested_at)} · {fmtRange(request.scope.recv_from, request.scope.recv_to)} · {request.model_version}</p>
      <p className="muted">Snapshot kho {request.publication_id ?? 'chưa có'}</p>
      {request.review_note && <p>{request.reviewed_by} · {request.review_note}</p>}
      {request.status === 'requested' && <div className="uc8-request-form">
        <label>Ghi chú xem xét<textarea required maxLength={2000} value={notes[request.id] ?? ''}
          onChange={(event) => setNotes({ ...notes, [request.id]: event.target.value })} /></label>
        <div className="candidate-actions">
          {(['accepted', 'rejected'] as const).map((status) => <button key={status} className="btn-ghost" type="button"
            disabled={busy != null || !notes[request.id]?.trim()} onClick={async () => {
              setBusy(request.id); setError('');
              try {
                await apiPost('/admin/uc8/requests/decision', { id: request.id, status, note: notes[request.id].trim() });
                refresh((n) => n + 1);
              } catch (e) { setError(e instanceof Error ? e.message : 'Không ghi được quyết định.'); }
              finally { setBusy(undefined); }
            }}>{UC8_REQUEST_STATUS[status]}</button>)}
        </div>
      </div>}
    </article>)}
  </>;
}
