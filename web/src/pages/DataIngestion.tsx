import { useEffect, useMemo, useState, type FormEvent } from 'react';
import { apiGet, apiGetJson, apiPostJson } from '../api/client';
import { axisStyle, Chart } from '../components/Chart';
import { DataTable } from '../components/DataTable';
import { QualityBadge } from '../components/QualityBadge';
import { fmtDateTime, fmtInt } from '../lib/format';
import { useApi } from '../lib/useApi';

type ConnectorOption = { name: string; label: string };
type VaersSnapshot = { year: number; snapshot_as_of: string | null; local_file_available: boolean };
type OptionsResponse = { data: { connectors: ConnectorOption[]; vaers_snapshots: VaersSnapshot[] } };
type Envelope<T> = { data: T };

const VAERS_CONNECTORS = new Set(['vaers_data', 'vaers_symptoms', 'vaers_vax']);

function loadBatches() {
  return apiGet('/meta/batches', { query: { limit: 50 } });
}

function Status({ status }: { status: string | null }) {
  if (!status) return <span className="badge badge-neutral">Chưa chạy</span>;
  return <QualityBadge kind={status === 'success' ? 'success' : status === 'failed' ? 'failed' : 'running'} />;
}

export function DataIngestion() {
  const options = useApi(() => apiGetJson<OptionsResponse>('/ingestion/options'), 'ingestion-options');
  const [refreshKey, setRefreshKey] = useState(0);
  const batchesState = useApi(loadBatches, `ingestion-batches:${refreshKey}`);
  const [connector, setConnector] = useState('vaers_data');
  const [mode, setMode] = useState<'live' | 'mock'>('live');
  const [year, setYear] = useState<number | undefined>();
  const [snapshotAsOf, setSnapshotAsOf] = useState('');
  const [submitting, setSubmitting] = useState(false);
  const [message, setMessage] = useState('');
  const [actionError, setActionError] = useState('');

  const connectorOptions = options.data?.data.connectors ?? [];
  const isVaers = VAERS_CONNECTORS.has(connector);
  const vaersSnapshots = options.data?.data.vaers_snapshots ?? [];
  const availableYears = [...new Set(vaersSnapshots.map((item) => item.year))].sort((a, b) => b - a);
  const selectedYear = year ?? availableYears[0];
  const snapshotsForYear = vaersSnapshots.filter((item) => item.year === selectedYear);
  const selectedSnapshot = snapshotsForYear.find((item) => item.snapshot_as_of === snapshotAsOf) ?? snapshotsForYear[0];

  useEffect(() => {
    if (year == null && availableYears.length) setYear(availableYears[0]);
  }, [year, availableYears.join(',')]);

  useEffect(() => {
    if (selectedSnapshot?.snapshot_as_of && snapshotAsOf !== selectedSnapshot.snapshot_as_of) {
      setSnapshotAsOf(selectedSnapshot.snapshot_as_of);
    }
  }, [selectedSnapshot?.snapshot_as_of, snapshotAsOf]);

  const batches = batchesState.data?.data ?? [];
  const active = batches.some((batch) => batch.status === 'running');
  useEffect(() => {
    const timer = window.setInterval(() => setRefreshKey((value) => value + 1), 4000);
    return () => window.clearInterval(timer);
  }, []);

  const latestByConnector = useMemo(() => {
    const latest = new Map<string, (typeof batches)[number]>();
    for (const batch of batches) if (!latest.has(batch.source_name)) latest.set(batch.source_name, batch);
    return latest;
  }, [batches]);
  const connectorRows = connectorOptions.map((item) => ({
    ...item,
    batch: latestByConnector.get(item.name),
  }));
  const history = [...batches].slice(0, 10).reverse();
  const busy = submitting || active;

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setMessage('');
    setActionError('');
    setSubmitting(true);
    try {
      await apiPostJson<Envelope<{ accepted: boolean }>>('/ingestion/run', {
        connector,
        mode,
        ...(isVaers ? { year: selectedYear, snapshot_as_of: selectedSnapshot?.snapshot_as_of ?? null } : {}),
      });
      setMessage(`Đã nhận yêu cầu nạp dữ liệu từ ${connector}. Bảng tiến độ sẽ tự cập nhật khi tác vụ chạy.`);
      setRefreshKey((value) => value + 1);
    } catch (error) {
      setActionError(error instanceof Error ? error.message : String(error));
    } finally {
      setSubmitting(false);
    }
  }

  if (options.error) return <p className="error">Không tải được cấu hình nguồn dữ liệu: {options.error}</p>;

  return (
    <>
      <h1>Nạp dữ liệu</h1>
      <p className="lede">Chạy nạp dữ liệu từ nguồn đã chọn và theo dõi tiến độ cùng lịch sử các lần nạp gần đây.</p>

      <section className="card">
        <header className="card-head">
          <div>
            <h2>Thực hiện nạp dữ liệu</h2>
            <p className="provenance">Chọn đầu nối và chế độ nguồn. Với VAERS, cần chọn năm và snapshot đã đăng ký.</p>
          </div>
        </header>
        <form className="ingestion-form" onSubmit={submit}>
          <label>
            Đầu nối dữ liệu
            <select value={connector} onChange={(event) => setConnector(event.target.value)} disabled={busy || options.loading}>
              {connectorOptions.map((item) => <option key={item.name} value={item.name}>{item.label}</option>)}
            </select>
          </label>
          <label>
            Chế độ nguồn
            <select value={mode} onChange={(event) => setMode(event.target.value as 'live' | 'mock')} disabled={busy}>
              <option value="live">Nguồn thật</option>
              <option value="mock">Máy chủ mô phỏng</option>
            </select>
          </label>
          {isVaers && (
            <>
              <label>
                Năm VAERS
                <select
                  value={selectedYear ?? ''}
                  onChange={(event) => setYear(Number(event.target.value))}
                  disabled={busy || !availableYears.length}
                >
                  {availableYears.map((item) => <option key={item} value={item}>{item}</option>)}
                </select>
              </label>
              <label>
                Ngày snapshot
                <select
                  value={selectedSnapshot?.snapshot_as_of ?? ''}
                  onChange={(event) => setSnapshotAsOf(event.target.value)}
                  disabled={busy || !snapshotsForYear.length}
                >
                  {snapshotsForYear.map((item) => (
                    <option key={`${item.year}-${item.snapshot_as_of}`} value={item.snapshot_as_of ?? ''}>
                      {item.snapshot_as_of ?? 'Snapshot chưa có ngày'}{item.local_file_available ? '' : ' (thiếu tệp ZIP trên máy)'}
                    </option>
                  ))}
                </select>
              </label>
            </>
          )}
          <button type="submit" className="ingestion-submit" disabled={busy || options.loading || (isVaers && mode === 'live' && !selectedSnapshot?.local_file_available)}>
            {busy ? 'Đang nạp dữ liệu…' : 'Bắt đầu nạp dữ liệu'}
          </button>
        </form>
        <p className="card-note">Dữ liệu được ghi vào kho PostgreSQL cục bộ. Chế độ mô phỏng yêu cầu máy chủ mô phỏng đang chạy.</p>
        {isVaers && mode === 'live' && selectedSnapshot && !selectedSnapshot.local_file_available && (
          <p className="card-note warn">Không tìm thấy ZIP đã chọn trong vùng lưu dữ liệu landing trên máy. Hãy tải tệp về trước khi nạp VAERS từ nguồn thật.</p>
        )}
        {message && <p className="card-note" role="status">{message}</p>}
        {actionError && <p className="card-note warn" role="alert">Không thể bắt đầu nạp dữ liệu: {actionError}</p>}
      </section>

      <div className="grid-2">
        <section className="card">
          <header className="card-head">
            <div>
              <h2>Trạng thái từng đầu nối</h2>
              <p className="provenance">Hiển thị lô mới nhất của mỗi đầu nối; lô đang chạy được cập nhật mỗi bốn giây.</p>
            </div>
          </header>
          {batchesState.error ? <p className="error">Không tải được trạng thái lô nạp: {batchesState.error}</p> : (
            <DataTable
              rows={connectorRows}
              rowKey={(row) => row.name}
              empty="Chưa đăng ký đầu nối nạp dữ liệu nào."
              columns={[
                { key: 'connector', header: 'Đầu nối', render: (row) => row.label },
                { key: 'records', header: 'Số bản ghi đã nạp', numeric: true, render: (row) => fmtInt(row.batch?.row_count ?? row.batch?.rows_fetched) },
                { key: 'started', header: 'Bắt đầu', render: (row) => fmtDateTime(row.batch?.started_at) },
                { key: 'finished', header: 'Hoàn tất', render: (row) => fmtDateTime(row.batch?.finished_at) },
                { key: 'status', header: 'Trạng thái', render: (row) => <Status status={row.batch?.status ?? null} /> },
              ]}
            />
          )}
          <p className="card-note">Khi đang chạy, số bản ghi là số dòng đã ghi đến thời điểm hiện tại; sau khi hoàn tất, đây là tổng số dòng của lô.</p>
        </section>

        <section className="card">
          <header className="card-head">
            <div>
              <h2>Lịch sử nạp dữ liệu</h2>
              <p className="provenance">Hiển thị {history.length} lô mới nhất; các lần cũ hơn được lược bỏ.</p>
            </div>
          </header>
          <Chart
            ariaLabel="Số bản ghi đã nạp theo từng lần chạy, tô màu theo trạng thái"
            height={320}
            option={(t) => ({
              grid: { left: 12, right: 20, top: 16, bottom: 70, containLabel: true },
              tooltip: {
                trigger: 'axis',
                axisPointer: { type: 'shadow' },
                formatter: (params: unknown) => {
                  const first = Array.isArray(params) ? params[0] : params;
                  const dataIndex = (first as { dataIndex?: number } | undefined)?.dataIndex;
                  const batch = dataIndex == null ? undefined : history[dataIndex];
                  return batch
                    ? `${batch.source_name} · ${batch.source_mode === 'mock' ? 'Mô phỏng' : 'Nguồn thật'}<br/>${fmtDateTime(batch.started_at)}<br/><b>${batch.status === 'success' ? 'Thành công' : batch.status === 'failed' ? 'Thất bại' : 'Đang chạy'}</b><br/>${fmtInt(batch.row_count ?? batch.rows_fetched)} bản ghi`
                    : '';
                },
              },
              xAxis: {
                type: 'category',
                data: history.map((batch) => `${batch.source_name}\n${fmtDateTime(batch.started_at)}`),
                ...axisStyle(t),
                axisLabel: { color: t.muted, fontSize: 10, interval: 0 },
              },
              yAxis: { type: 'value', min: 0, ...axisStyle(t) },
              series: [{
                name: 'Số bản ghi đã nạp',
                type: 'bar',
                data: history.map((batch) => ({
                  value: batch.row_count ?? batch.rows_fetched ?? 0,
                  itemStyle: { color: batch.status === 'success' ? t.good : batch.status === 'failed' ? t.critical : t.warning },
                })),
                barMaxWidth: 38,
                itemStyle: { borderRadius: [4, 4, 0, 0] },
              }],
            })}
          />
          <div className="ingestion-legend" aria-label="Chú giải trạng thái lô nạp">
            <span><i className="status-dot good" />Thành công</span>
            <span><i className="status-dot warning" />Đang chạy</span>
            <span><i className="status-dot critical" />Thất bại</span>
          </div>
        </section>
      </div>
    </>
  );
}
