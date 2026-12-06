import { useState } from 'react';
import { apiGet, apiPost, type ApiResponse } from '../../api/client';
import { fmtDec, METRIC_LABEL } from '../../lib/analysisLabels';
import { fmtAsOf, fmtInt } from '../../lib/format';
import { useCan } from '../../lib/permissions';
import { useApi } from '../../lib/useApi';
import { ChartCard } from '../ChartCard';
import { type Column, DataTable } from '../DataTable';
import { Modal } from '../Modal';
import { StatusBadge } from '../QualityBadge';

import { UC8RequestQueue } from './UC8RequestQueue';
import { UC8Releases } from './UC8Releases';
type Model = ApiResponse<'/admin/model/registry'>['data'][number];
type Shift = ApiResponse<'/admin/model/shift'>['data'][number];
type Decision = ApiResponse<'/admin/model/decisions'>['data'][number];
type Action = 'approve' | 'reject';

const ACTION_LABEL: Record<Action, string> = { approve: 'Duyệt', reject: 'Từ chối' };
const metricName = (n: string) => METRIC_LABEL[n] ?? n.toUpperCase();

function DecisionModal({
  model,
  action,
  onClose,
  onDone,
}: {
  model: Model;
  action: Action;
  onClose: () => void;
  onDone: () => void;
}) {
  const [note, setNote] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string>();

  async function submit() {
    setBusy(true);
    setError(undefined);
    try {
      await apiPost('/admin/model/decision', { model_version: model.model_version, action, note: note.trim() || null });
      onDone();
    } catch (e) {
      setError((e as Error).message);
      setBusy(false);
    }
  }

  return (
    <Modal
      title={`${ACTION_LABEL[action]} mô hình ${model.model_version}?`}
      onClose={onClose}
      busy={busy}
      footer={
        <>
          <button type="button" className="btn-ghost" onClick={onClose} disabled={busy}>
            Hủy
          </button>
          <button type="button" className={action === 'reject' ? 'btn-danger' : 'btn-primary'} onClick={submit} disabled={busy}>
            {busy ? 'Đang ghi…' : `Xác nhận ${ACTION_LABEL[action].toLowerCase()}`}
          </button>
        </>
      }
    >
      <p>
        Hệ thống <strong>chỉ ghi lại quyết định của bạn</strong> (người quyết định và thời điểm). Nó không tự đưa mô hình vào chạy và
        không thay mô hình đang hoạt động. Mỗi mô hình ứng viên chỉ được quyết định một lần.
      </p>
      <label className="modal-field">
        Ghi chú (tùy chọn)
        <textarea value={note} maxLength={1000} rows={3} onChange={(e) => setNote(e.target.value)} disabled={busy} />
      </label>
      {error && (
        <p className="error" role="alert">
          Không ghi được quyết định: {error}
        </p>
      )}
    </Modal>
  );
}

function CandidateCard({
  model,
  active,
  canDecide,
  onDecide,
}: {
  model: Model;
  active: Model | undefined;
  canDecide: boolean;
  onDecide: (m: Model, a: Action) => void;
}) {
  const names = [...new Set([...model.metrics.map((m) => m.metric_name), ...(active?.metrics ?? []).map((m) => m.metric_name)])];
  const val = (m: Model | undefined, name: string) => {
    const x = m?.metrics.find((k) => k.metric_name === name);
    return x ? fmtDec(x.metric_value, 3) : '—';
  };
  const n = model.metrics.find((m) => m.n)?.n;
  return (
    <div className="candidate">
      <h3>
        Ứng viên <code>{model.model_version}</code>
      </h3>
      <p className="muted">
        Mục tiêu: {model.target} · huấn luyện lúc {fmtAsOf(model.trained_at)} trên báo cáo nhận (recvdate) {model.train_window}
        {n != null && ` · đánh giá trên ${fmtInt(n)} mẫu holdout`}.
      </p>
      {names.length > 0 && (
        <table className="compare">
          <thead>
            <tr>
              <th>Chỉ số</th>
              <th className="num">{active ? `Đang chạy (${active.model_version})` : 'Đang chạy'}</th>
              <th className="num">Ứng viên</th>
            </tr>
          </thead>
          <tbody>
            {names.map((name) => (
              <tr key={name}>
                <td>{metricName(name)}</td>
                <td className="num">{val(active, name)}</td>
                <td className="num">{val(model, name)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
      {model.decision ? (
        <p>
          <StatusBadge tone={model.decision.action === 'approve' ? 'good' : 'critical'}>
            {model.decision.action === 'approve' ? 'Đã duyệt' : 'Đã từ chối'}
          </StatusBadge>{' '}
          <span className="muted">
            bởi {model.decision.decided_by} lúc {fmtAsOf(model.decision.decided_at)}
            {model.decision.note && ` — ${model.decision.note}`}
          </span>
        </p>
      ) : (
        canDecide && (
          <div className="candidate-actions">
            <button type="button" className="btn-danger-ghost" onClick={() => onDecide(model, 'reject')}>
              Từ chối
            </button>
            <button type="button" className="btn-primary" onClick={() => onDecide(model, 'approve')}>
              Duyệt
            </button>
          </div>
        )
      )}
    </div>
  );
}

const SHIFT_COLUMNS: Column<Shift>[] = [
  { key: 'f', header: 'Đặc trưng', render: (r) => r.feature, sortValue: (r) => r.feature },
  { key: 'psi', header: 'PSI', numeric: true, render: (r) => fmtDec(r.psi, 3), sortValue: (r) => r.psi },
  {
    key: 'u',
    header: 'Tỷ lệ UNKNOWN',
    numeric: true,
    render: (r) => (r.unknown_rate == null ? '—' : `${fmtDec(r.unknown_rate * 100, 1)}%`),
    sortValue: (r) => r.unknown_rate,
  },
  { key: 'nb', header: 'n baseline', numeric: true, render: (r) => fmtInt(r.n_baseline), sortValue: (r) => r.n_baseline },
  { key: 'nc', header: 'n hiện tại', numeric: true, render: (r) => fmtInt(r.n_current), sortValue: (r) => r.n_current },
  { key: 'bw', header: 'Cửa sổ baseline', render: (r) => r.baseline_window },
  { key: 'cw', header: 'Cửa sổ hiện tại', render: (r) => r.current_window },
  {
    key: 'a',
    header: 'Cảnh báo',
    render: (r) => (r.alert ? <StatusBadge tone="warning">Cảnh báo</StatusBadge> : <StatusBadge tone="good">Bình thường</StatusBadge>),
    sortValue: (r) => Number(r.alert),
  },
];

const DECISION_COLUMNS: Column<Decision>[] = [
  { key: 'at', header: 'Thời điểm', render: (r) => fmtAsOf(r.decided_at), sortValue: (r) => r.decided_at },
  { key: 'm', header: 'Mô hình', render: (r) => r.model_version },
  {
    key: 'a',
    header: 'Quyết định',
    render: (r) => (
      <StatusBadge tone={r.action === 'approve' ? 'good' : 'critical'}>{r.action === 'approve' ? 'Đã duyệt' : 'Đã từ chối'}</StatusBadge>
    ),
  },
  { key: 'by', header: 'Người quyết định', render: (r) => r.decided_by },
  { key: 'n', header: 'Ghi chú', render: (r) => r.note ?? '—' },
];

export function ModelSection() {
  const canDecide = useCan('modelMonitoring');
  const [reload, setReload] = useState(0);
  const registry = useApi(() => apiGet('/admin/model/registry'), `admin:registry:${reload}`);
  const shift = useApi(() => apiGet('/admin/model/shift'), `admin:shift:${reload}`);
  const decisions = useApi(() => apiGet('/admin/model/decisions'), `admin:decisions:${reload}`);
  const [pending, setPending] = useState<{ model: Model; action: Action }>();

  const models = registry.data?.data ?? [];
  const active = models.find((m) => m.status === 'active');
  const candidates = models.filter((m) => m.status === 'candidate');
  const shifts = shift.data?.data ?? [];
  const history = decisions.data?.data ?? [];
  const loading = registry.loading && !registry.data;
  const noModelData = !!registry.data && models.length === 0;
  const alerts = shifts.filter((s) => s.alert).length;
  const error = registry.error ?? shift.error ?? decisions.error;

  return (
    <section id="model" className="model-section">
      <UC8RequestQueue />
      <UC8Releases round={reload} onDone={() => setReload((n) => n + 1)} />
      <ChartCard
        title="Theo dõi mô hình dự báo"
        subtitle={
          active
            ? `Mô hình đang chạy: ${active.model_version} (mục tiêu ${active.target}). PSI so phân phối đặc trưng giữa cửa sổ baseline và cửa sổ hiện tại.`
            : 'PSI so phân phối đặc trưng giữa cửa sổ baseline và cửa sổ hiện tại của mô hình đang chạy.'
        }
        n={shifts.length ? `${fmtInt(shifts.length)} đặc trưng · ${fmtInt(alerts)} cảnh báo` : undefined}
        meta={shift.data?.meta}
        rows={shifts}
        csvName="van_hanh_lech_phan_phoi.csv"
        state={{ loading, error }}
        notes={[
          'Cảnh báo do nhóm mô hình đặt trong dữ liệu; trang này không tự đặt ngưỡng. Cảnh báo không chứng minh mô hình hỏng và không tự thay mô hình.',
        ]}
      >
        {noModelData ? (
          <p className="muted card-empty">
            Chưa có dữ liệu mô hình. Dữ liệu này do nhóm mô hình bàn giao (xem docs/analysis_results_contract.md) và được nạp bằng make
            load-analysis.
          </p>
        ) : (
          <>
            <DataTable
              rows={shifts}
              columns={SHIFT_COLUMNS}
              rowKey={(r) => `${r.feature}:${r.current_window}`}
              defaultSort={{ key: 'psi', dir: 'desc' }}
              empty={active ? 'Mô hình đang chạy chưa có dữ liệu lệch phân phối.' : 'Chưa có mô hình đang chạy nên chưa có dữ liệu lệch phân phối.'}
            />
            <h3>Ứng viên chờ quyết định</h3>
            {candidates.length === 0 ? (
              <p className="muted">Không có mô hình ứng viên nào.</p>
            ) : (
              candidates.map((m) => (
                <CandidateCard key={m.model_version} model={m} active={active} canDecide={canDecide} onDecide={(model, action) => setPending({ model, action })} />
              ))
            )}
            <h3>Lịch sử quyết định</h3>
            <DataTable rows={history} columns={DECISION_COLUMNS} rowKey={(r) => String(r.decision_id)} pageSize={8} empty="Chưa có quyết định nào." />
          </>
        )}
      </ChartCard>
      {pending && (
        <DecisionModal
          model={pending.model}
          action={pending.action}
          onClose={() => setPending(undefined)}
          onDone={() => {
            setPending(undefined);
            setReload((n) => n + 1);
          }}
        />
      )}
    </section>
  );
}
