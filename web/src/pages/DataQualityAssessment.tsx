import { useMemo, useState, type KeyboardEvent } from 'react';
import { apiGetJson } from '../api/client';
import { QualityBadge, StatusBadge } from '../components/QualityBadge';
import { fmtDateTime, fmtInt, fmtNumber } from '../lib/format';
import { useApi } from '../lib/useApi';

type Dimension = 'completeness' | 'integrity' | 'consistency' | 'timeliness' | 'validity';
type ColumnProfile = { column_name: string; null_count: number; null_rate: number | string };
type TableProfile = {
  schema_name: string;
  table_name: string;
  row_count: number;
  profiled_at: string;
  columns: ColumnProfile[];
};
type QualityCheck = {
  check_name: string;
  check_source: 'rules' | 'dbt';
  dimension: Dimension | null;
  assessed_table: string | null;
  assessed_count: number | null;
  violation_pct: number | null;
  violation_basis: string;
  severity: 'error' | 'warning';
  passed: boolean;
  observed_value: number | string | null;
  threshold: string | null;
  message: string | null;
};
type Batch = {
  batch_id: string;
  source_name: string;
  source_mode: string;
  started_at: string;
  finished_at: string | null;
  status: string;
  rows_fetched: number | null;
  row_count: number | null;
} | null;
type Assessment = {
  run: {
    run_id: string;
    ran_at: string;
    n_checks: number;
    n_passed: number;
    n_error_failed: number;
    n_warning_failed: number;
    batch_id: string | null;
  } | null;
  assessed_batch: Batch;
  latest_successful_batch: Batch;
  checks: QualityCheck[];
  tables: TableProfile[];
};
type Envelope<T> = { data: T };

const DIMENSIONS: { id: Dimension; label: string }[] = [
  { id: 'completeness', label: 'Tính đầy đủ' },
  { id: 'integrity', label: 'Tính toàn vẹn' },
  { id: 'consistency', label: 'Tính nhất quán' },
  { id: 'timeliness', label: 'Tính kịp thời' },
  { id: 'validity', label: 'Tính hợp lệ' },
];

const fmtPct = (value: number | null | undefined, digits = 1) =>
  value == null || !Number.isFinite(value) ? 'Chưa có dữ liệu' : `${value.toFixed(digits)}%`;

function polygonPoint(index: number, value: number, radius: number, center = 250) {
  const angle = ((-90 + index * 72) * Math.PI) / 180;
  const distance = (Math.max(0, Math.min(100, value)) / 100) * radius;
  return [center + Math.cos(angle) * distance, center + Math.sin(angle) * distance] as const;
}

function Pentagon({
  scores,
  selected,
  onSelect,
}: {
  scores: Record<Dimension, number | null>;
  selected: Dimension;
  onSelect: (dimension: Dimension) => void;
}) {
  const radius = 158;
  const center = 250;
  const pointString = (value: number) => DIMENSIONS.map((_, i) => polygonPoint(i, value, radius, center).join(',')).join(' ');
  const dataPoints = DIMENSIONS.map((dimension, i) => polygonPoint(i, scores[dimension.id] ?? 0, radius, center));
  return (
    <svg className="quality-pentagon" viewBox="0 0 500 455" role="group" aria-label="Biểu đồ radar gồm năm chiều chất lượng dữ liệu">
      {[20, 40, 60, 80, 100].map((level) => (
        <polygon key={level} points={pointString(level)} className="quality-gridline" />
      ))}
      {DIMENSIONS.map((dimension, i) => {
        const [x, y] = polygonPoint(i, 100, radius, center);
        return <line key={dimension.id} x1={center} y1={center} x2={x} y2={y} className="quality-axis" />;
      })}
      {dataPoints.every((_, i) => scores[DIMENSIONS[i].id] != null) && (
        <polygon points={dataPoints.map(([x, y]) => `${x},${y}`).join(' ')} className="quality-score-area" />
      )}
      {dataPoints.map(([x, y], i) => (
        <circle key={DIMENSIONS[i].id} cx={x} cy={y} r={selected === DIMENSIONS[i].id ? 6 : 4} className="quality-score-point" />
      ))}
      {DIMENSIONS.map((dimension, i) => {
        const [x, y] = polygonPoint(i, 115, radius, center);
        const textAnchor = x < center - 20 ? 'end' : x > center + 20 ? 'start' : 'middle';
        const score = scores[dimension.id];
        return (
          <g
            key={dimension.id}
            className={`quality-axis-label${selected === dimension.id ? ' selected' : ''}`}
            role="button"
            tabIndex={0}
            aria-pressed={selected === dimension.id}
            aria-label={`${dimension.label}: ${fmtPct(score)}`}
            onClick={() => onSelect(dimension.id)}
            onKeyDown={(event: KeyboardEvent<SVGGElement>) => {
              if (event.key === 'Enter' || event.key === ' ') {
                event.preventDefault();
                onSelect(dimension.id);
              }
            }}
          >
            <text x={x} y={y - 3} textAnchor={textAnchor}>{dimension.label}</text>
            <text x={x} y={y + 14} textAnchor={textAnchor} className="quality-axis-value">{fmtPct(score)}</text>
          </g>
        );
      })}
    </svg>
  );
}

function ScoreFor({ dimension, scores }: { dimension: Dimension; scores: Record<Dimension, number | null> }) {
  const value = scores[dimension];
  return <span className="quality-detail-score">{fmtPct(value)}</span>;
}

export function DataQualityAssessment({ showHeading = true }: { showHeading?: boolean }) {
  const { data, error, loading } = useApi(
    () => apiGetJson<Envelope<Assessment>>('/meta/quality/assessment'),
    'latest-quality-assessment',
  );
  const [selected, setSelected] = useState<Dimension>('completeness');
  const assessment = data?.data;
  const run = assessment?.run;
  const checks = assessment?.checks ?? [];
  const tables = assessment?.tables ?? [];

  const scores = useMemo<Record<Dimension, number | null>>(() => {
    // Tỷ lệ ô không thiếu, chỉ tính trên các bảng có dữ liệu. Bảng rỗng không kéo điểm về 0
    // mà được nêu riêng thành cảnh báo (emptyTables) để người xem biết tầng nào chưa có dữ liệu.
    const cells = tables.flatMap((table) => table.columns.map((column) => ({ table, column })));
    const totalCells = cells.reduce((sum, { table }) => sum + table.row_count, 0);
    const missingCells = cells.reduce((sum, { column }) => sum + Number(column.null_count ?? 0), 0);
    const completeness = totalCells > 0 ? 100 * (1 - missingCells / totalCells) : null;
    const scoreFor = (dimension: Dimension) => {
      const applicable = checks.filter((check) => check.dimension === dimension);
      return applicable.length ? 100 * applicable.filter((check) => check.passed).length / applicable.length : null;
    };
    const freshnessCheck = checks.find((check) => check.check_name === 'latest_batch_freshness_days');
    const maxAgeDays = Number(freshnessCheck?.threshold?.match(/<=\s*([\d.]+)/)?.[1] ?? 7);
    const latestIngestAt = assessment?.latest_successful_batch?.finished_at;
    const ageDays = latestIngestAt ? Math.max(0, (Date.now() - new Date(latestIngestAt).getTime()) / 86_400_000) : null;
    const timeliness = ageDays == null ? null : Math.max(0, (1 - ageDays / maxAgeDays) * 100);
    return {
      completeness,
      integrity: scoreFor('integrity'),
      consistency: scoreFor('consistency'),
      timeliness,
      validity: scoreFor('validity'),
    };
  }, [assessment, checks, tables]);

  const selectedDimension = DIMENSIONS.find((dimension) => dimension.id === selected)!;
  const laterBatch = Boolean(
    run && assessment?.latest_successful_batch?.finished_at &&
    new Date(assessment.latest_successful_batch.finished_at).getTime() > new Date(run.ran_at).getTime(),
  );
  const freshnessCheck = checks.find((check) => check.check_name === 'latest_batch_freshness_days');
  const maxAgeDays = Number(freshnessCheck?.threshold?.match(/<=\s*([\d.]+)/)?.[1] ?? 7);
  const latestIngestAt = assessment?.latest_successful_batch?.finished_at;
  const ageDays = latestIngestAt ? Math.max(0, (Date.now() - new Date(latestIngestAt).getTime()) / 86_400_000) : null;
  const selectedChecks = checks.filter((check) => check.dimension === selected);
  const emptyTables = tables.filter((table) => table.row_count === 0);

  if (error) return <p className="error">Không tải được kết quả đánh giá chất lượng: {error}</p>;

  return (
    <>
      {showHeading && <>
        <h1>Đánh giá chất lượng dữ liệu</h1>
      </>}
      {loading && !assessment && <p className="loading">Đang tải kết quả đánh giá chất lượng…</p>}
      {!loading && !run && (
        <section className="card"><p className="muted">Chưa có kết quả đánh giá chất lượng. Hãy chạy chuyển đổi và đánh giá chất lượng ở phần trên.</p></section>
      )}
      {run && assessment && (
        <>
          <section className="card quality-run-summary">
            <div>
              <h2>Lần đánh giá gần nhất</h2>
              <p className="provenance">{fmtDateTime(run.ran_at)} · đạt {fmtInt(run.n_passed)}/{fmtInt(run.n_checks)} kiểm tra</p>
            </div>
            {laterBatch ? (
              <StatusBadge tone="warning">Có lô nạp mới hơn; hãy chạy lại chuyển đổi và đánh giá chất lượng</StatusBadge>
            ) : run.n_error_failed ? (
              <StatusBadge tone="critical">Cổng chất lượng không đạt</StatusBadge>
            ) : (
              <StatusBadge tone="good">Cổng chất lượng đạt</StatusBadge>
            )}
          </section>

          {laterBatch && <p className="card-note warn">Có lô mới hơn; kết quả này chưa đánh giá lô đó.</p>}

          <div className="quality-assessment-layout">
            <section className="card quality-radar-card">
              <header className="card-head">
                <div>
                  <h2>Năm chiều chất lượng dữ liệu</h2>
                </div>
              </header>
              <Pentagon scores={scores} selected={selected} onSelect={setSelected} />
            </section>

            <section className="card quality-detail-card" aria-live="polite">
              <header className="card-head">
                <div>
                  <h2>{selectedDimension.label}</h2>
                </div>
                <ScoreFor dimension={selected} scores={scores} />
              </header>

              {selected === 'completeness' && (
                <div className="quality-detail-scroll">
                  {emptyTables.length > 0 && (
                    <p className="card-note warn">
                      {fmtInt(emptyTables.length)} bảng chưa có dữ liệu, không tính vào điểm đầy đủ:{' '}
                      {emptyTables.map((table, i) => (
                        <span key={`${table.schema_name}.${table.table_name}`}>
                          {i > 0 && ', '}
                          <code>{table.schema_name}.{table.table_name}</code>
                        </span>
                      ))}
                    </p>
                  )}
                  {tables.map((table) => (
                    <details className="quality-table-detail" key={`${table.schema_name}.${table.table_name}`}>
                      <summary>
                        <code>{table.schema_name}.{table.table_name}</code>
                        {table.row_count === 0
                          ? <StatusBadge tone="warning">Bảng rỗng</StatusBadge>
                          : <span>{fmtInt(table.row_count)} bản ghi</span>}
                      </summary>
                      <div className="table-wrap">
                        <table>
                          <thead><tr><th>Trường</th><th className="num">Giá trị thiếu</th><th className="num">Tỷ lệ thiếu</th></tr></thead>
                          <tbody>
                            {table.columns.map((column) => (
                              <tr key={column.column_name}>
                                <td><code>{column.column_name}</code></td>
                                <td className="num">{fmtInt(column.null_count)}</td>
                                <td className="num">{fmtPct(Number(column.null_rate) * 100, 2)}</td>
                              </tr>
                            ))}
                          </tbody>
                        </table>
                      </div>
                    </details>
                  ))}
                  {!tables.length && <p className="muted">Lần đánh giá này chưa lưu thống kê trường dữ liệu.</p>}
                  {selectedChecks.length > 0 && (
                    <div className="table-wrap">
                      <h3>Kiểm tra tính đầy đủ</h3>
                      <table>
                        <thead><tr><th>Ràng buộc</th><th>Trạng thái</th><th className="num">Giá trị đo</th></tr></thead>
                        <tbody>
                          {selectedChecks.map((check) => (
                            <tr key={`${check.check_source}:${check.check_name}`}>
                              <td><code>{check.check_name}</code>{check.message && <div className="muted quality-check-message">{check.message}</div>}</td>
                              <td><QualityBadge kind={check.passed ? 'pass' : check.severity === 'error' ? 'error' : 'warning'} /></td>
                              <td className="num">{fmtNumber(check.observed_value)}{check.threshold ? <div className="muted">{check.threshold}</div> : null}</td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  )}
                </div>
              )}

              {selected === 'timeliness' && (
                <div className="quality-timeliness">
                  <dl>
                    <dt>Lần nạp dữ liệu thành công gần nhất</dt>
                    <dd>{latestIngestAt ? fmtDateTime(latestIngestAt) : 'Chưa ghi nhận'}</dd>
                    <dt>Tuổi dữ liệu hiện tại</dt>
                    <dd>{ageDays == null ? 'Chưa có dữ liệu' : `${ageDays.toFixed(2)} ngày`}</dd>
                    <dt>Tuổi tối đa cho phép</dt>
                    <dd>{maxAgeDays} ngày</dd>
                    <dt>Điểm kịp thời</dt>
                    <dd>{fmtPct(scores.timeliness)}</dd>
                  </dl>
                </div>
              )}

              {selected !== 'completeness' && selected !== 'timeliness' && (
                <div className="quality-detail-scroll">
                  {!selectedChecks.length ? <p className="muted">Chưa có kiểm tra nào được ánh xạ vào chiều này.</p> : (
                    <div className="table-wrap">
                      <table>
                        <thead>
                          <tr><th>Ràng buộc</th><th>Trạng thái</th><th className="num">Giá trị đo</th><th className="num">Số bản ghi xét</th><th className="num">Tỷ lệ vi phạm</th></tr>
                        </thead>
                        <tbody>
                          {selectedChecks.map((check) => (
                            <tr key={`${check.check_source}:${check.check_name}`}>
                              <td>
                                <code>{check.check_name}</code>
                                {check.assessed_table && <div className="muted"><code>{check.assessed_table}</code></div>}
                                {check.message && <div className="muted quality-check-message">{check.message}</div>}
                              </td>
                              <td><QualityBadge kind={check.passed ? 'pass' : check.severity === 'error' ? 'error' : 'warning'} /></td>
                              <td className="num">{fmtNumber(check.observed_value)}{check.threshold ? <div className="muted">{check.threshold}</div> : null}</td>
                              <td className="num">{check.assessed_count == null ? 'N/A' : fmtInt(check.assessed_count)}</td>
                              <td className="num">
                                {fmtPct(check.violation_pct, 3)}
                                {check.violation_basis !== 'unavailable' && <div className="muted quality-check-message">{check.violation_basis}</div>}
                              </td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  )}
                </div>
              )}
            </section>
          </div>
        </>
      )}
    </>
  );
}
