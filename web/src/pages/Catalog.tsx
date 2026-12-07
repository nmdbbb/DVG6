import { useSearchParams } from 'react-router-dom';
import { apiGet, apiGetJson } from '../api/client';
import type { CatalogColumn, CatalogTable } from '../api/client';
import { ChartCard } from '../components/ChartCard';
import { DataTable } from '../components/DataTable';
import { FilterBar } from '../components/FilterBar';
import { StatusBadge, type Tone } from '../components/QualityBadge';
import { fmtDateTime, fmtInt, fmtPct } from '../lib/format';
import { useApi } from '../lib/useApi';

const SCHEMAS = ['raw', 'staging', 'core', 'analytics', 'meta'];
const NO_COMMENT = 'Chưa có mô tả';
const LAYER_LABELS: Record<string, string> = {
  raw: 'Dữ liệu thô (raw)',
  staging: 'Làm sạch ban đầu (staging)',
  core: 'Kho dữ liệu chuẩn (core)',
  analytics: 'Phân tích (analytics)',
  meta: 'Siêu dữ liệu',
};
const KEY_LABELS: Record<string, string> = {
  'Primary key': 'Khóa chính',
  'Foreign key': 'Khóa ngoại',
  Unique: 'Duy nhất',
};

type Envelope<T> = { data: T };
type LineageNode = {
  unique_id: string;
  name: string;
  schema_name: string | null;
  table_name: string | null;
  resource_type: string;
  description: string | null;
};
type TableLineage = {
  available: boolean;
  reason: string | null;
  current?: { schema_name: string; table_name: string };
  upstream: LineageNode[];
  downstream: LineageNode[];
  generated_at?: string | null;
};
type QualityCheck = {
  check_name: string;
  check_source: string;
  dimension: string | null;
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
type QualityAssessment = {
  run: { ran_at: string; n_checks: number; n_passed: number } | null;
  checks: QualityCheck[];
};

function objectLabel(kind: string) {
  if (kind === 'materialized view') return 'Khung nhìn vật hóa';
  if (kind === 'view') return 'Khung nhìn';
  return 'Bảng';
}

function resourceLabel(type: string) {
  if (type === 'source') return 'nguồn dữ liệu';
  if (type === 'model') return 'mô hình dbt';
  return type;
}

function dimensionLabel(dimension: string | null) {
  const labels: Record<string, string> = {
    completeness: 'Đầy đủ',
    integrity: 'Toàn vẹn',
    consistency: 'Nhất quán',
    timeliness: 'Kịp thời',
    validity: 'Hợp lệ',
  };
  return dimension ? labels[dimension] ?? dimension : 'Chưa phân nhóm';
}

function violationBasisLabel(basis: string) {
  const labels: Record<string, string> = {
    'observed rate from quality rule': 'Tỷ lệ do quy tắc chất lượng trả về',
    'observed count divided by profiled table rows': 'Số vi phạm theo quy tắc chia cho số bản ghi đã thống kê',
    'aggregate discrepancy divided by profiled table rows': 'Độ chênh lệch tổng hợp chia cho số bản ghi đã thống kê',
    'table-level constraint; row violation percentage is not applicable': 'Ràng buộc cấp bảng; không áp dụng tỷ lệ vi phạm theo bản ghi',
  };
  return labels[basis] ?? basis;
}

export function Catalog() {
  const [params, setParams] = useSearchParams();
  const schema = params.get('schema') ?? undefined;
  const selected = params.get('table') ?? undefined;

  const tables = useApi(() => apiGet('/catalog/tables', { query: { schema } }), `tables:${schema}`);
  const columns = useApi(
    () => selected
      ? apiGet('/catalog/tables/{name}/columns', { path: { name: selected } })
      : Promise.resolve(undefined),
    `columns:${selected}`,
  );
  const lineage = useApi(
    () => selected
      ? apiGetJson<Envelope<TableLineage>>(`/catalog/tables/${encodeURIComponent(selected)}/lineage`)
      : Promise.resolve(undefined),
    `lineage:${selected}`,
  );
  const quality = useApi(
    () => apiGetJson<Envelope<QualityAssessment>>('/meta/quality/assessment'),
    'catalog-quality-assessment',
  );

  function toggleTable(table: CatalogTable) {
    const name = `${table.schema_name}.${table.table_name}`;
    setParams((previous) => {
      const next = new URLSearchParams(previous);
      if (next.get('table') === name) next.delete('table');
      else next.set('table', name);
      return next;
    }, { replace: true });
  }

  function openLineageNode(node: LineageNode) {
    const schema = node.schema_name;
    const table = node.table_name;
    if (!schema || !table) return;
    setParams((previous) => {
      const next = new URLSearchParams(previous);
      next.set('table', `${schema}.${table}`);
      if (SCHEMAS.includes(schema)) next.set('schema', schema);
      else next.delete('schema');
      return next;
    }, { replace: true });
  }

  if (tables.error) return <p className="error">Không tải được danh mục dữ liệu: {tables.error}</p>;

  const checksByTable = new Map<string, QualityCheck[]>();
  for (const check of quality.data?.data.checks ?? []) {
    if (!check.assessed_table) continue;
    const checks = checksByTable.get(check.assessed_table) ?? [];
    checks.push(check);
    checksByTable.set(check.assessed_table, checks);
  }

  function tableQualityStatus(tableName: string): { tone: Tone; label: string } {
    if (quality.error) return { tone: 'neutral', label: 'Không tải được' };
    if (quality.loading) return { tone: 'neutral', label: 'Đang tải' };
    if (!quality.data?.data.run) return { tone: 'neutral', label: 'Chưa đánh giá' };
    const checks = checksByTable.get(tableName) ?? [];
    if (!checks.length) return { tone: 'neutral', label: 'Chưa đánh giá' };
    if (checks.some((check) => !check.passed && check.severity === 'error')) return { tone: 'critical', label: 'Không đạt' };
    if (checks.some((check) => !check.passed)) return { tone: 'warning', label: 'Cảnh báo' };
    return { tone: 'good', label: 'Đạt' };
  }

  const exportRows = (tables.data?.data ?? []).map((table) => ({
    ...table,
    quality_status: tableQualityStatus(`${table.schema_name}.${table.table_name}`).label,
  }));

  const expandedDetails = (table: CatalogTable) => {
    const tableName = `${table.schema_name}.${table.table_name}`;
    const isSelected = tableName === selected;
    const tableColumns = (columns.data?.data ?? []) as CatalogColumn[];
    const qualityChecks = isSelected
      ? (quality.data?.data.checks ?? []).filter((check) => check.assessed_table === tableName)
      : [];
    const tableLineage = isSelected ? lineage.data?.data : undefined;

    return (
      <div className="catalog-expanded">
        <h3>Thông tin bảng</h3>
        <ul className="catalog-overview-list">
          <li><strong>Mục đích:</strong> {table.comment ?? NO_COMMENT}</li>
          <li><strong>Tầng dữ liệu:</strong> {LAYER_LABELS[table.schema_name] ?? table.schema_name} · <strong>Loại:</strong> {objectLabel(table.kind)}</li>
          <li><strong>Số bản ghi:</strong> {fmtInt(table.row_count)} · <strong>Số trường:</strong> {fmtInt(table.column_count)}</li>
          <li><strong>Thống kê gần nhất:</strong> {fmtDateTime(table.profiled_at)}</li>
        </ul>

        <h3>Trường</h3>
        {columns.error && <p className="error">Không tải được siêu dữ liệu trường: {columns.error}</p>}
        {columns.loading && isSelected && <p className="muted">Đang tải siêu dữ liệu trường…</p>}
        {!columns.loading && !columns.error && isSelected && tableColumns.length === 0 && (
          <p className="muted">Chưa có siêu dữ liệu trường cho bảng này.</p>
        )}
        {isSelected && !columns.loading && tableColumns.length > 0 && (
          <ul className="catalog-column-list">
            {tableColumns.map((column) => (
              <li key={column.column_name}>
                <div className="catalog-column-heading">
                  <code>{column.column_name}</code>
                  <code className="muted">{column.data_type}</code>
                </div>
                <p>
                  <strong>Khóa:</strong> {column.key_types?.length ? column.key_types.map((key) => KEY_LABELS[key] ?? key).join(', ') : 'Không'}
                  {' · '}<strong>Cho phép trống:</strong> {column.nullable ? 'Có' : 'Không'}
                  {' · '}<strong>Giá trị thiếu:</strong> {column.null_count == null ? 'Chưa được thống kê' : `${fmtInt(column.null_count)} (${fmtPct(column.null_rate)})`}
                </p>
                <p><strong>Mô tả:</strong> {column.comment ?? NO_COMMENT}</p>
              </li>
            ))}
          </ul>
        )}

        <h3>Đánh giá chất lượng</h3>
        {quality.error && <p className="error">Không tải được kết quả đánh giá chất lượng: {quality.error}</p>}
        {quality.loading && isSelected && <p className="muted">Đang tải kết quả đánh giá chất lượng…</p>}
        {!quality.loading && isSelected && qualityChecks.length === 0 && (
          <p className="muted">
            {quality.data?.data.run
              ? 'Không có phép kiểm tra chất lượng nào được liên kết với bảng này trong lần đánh giá gần nhất.'
              : 'Chưa có lần đánh giá chất lượng nào được ghi nhận.'}
          </p>
        )}
        {isSelected && !quality.loading && qualityChecks.length > 0 && (
          <>
            {quality.data?.data.run && <p className="catalog-section-note">Lần đánh giá gần nhất: {fmtDateTime(quality.data.data.run.ran_at)}</p>}
            <ul className="catalog-quality-list">
              {qualityChecks.map((check) => (
                <li key={`${check.check_source}:${check.check_name}`}>
                  <div className="catalog-column-heading">
                    <code>Mã kiểm tra: {check.check_name}</code>
                    <span className={check.passed ? 'catalog-check-pass' : 'catalog-check-fail'}>
                      {check.passed ? 'Đạt' : `Không đạt · ${check.severity === 'error' ? 'Lỗi' : 'Cảnh báo'}`}
                    </span>
                  </div>
                  <p>Nhóm: {dimensionLabel(check.dimension)}{check.threshold ? ` · Ngưỡng: ${check.threshold}` : ''}</p>
                  {check.violation_pct != null && <p>Tỷ lệ vi phạm/chênh lệch: {check.violation_pct.toFixed(2)}% · {violationBasisLabel(check.violation_basis)}</p>}
                  {check.assessed_count != null && !check.violation_basis.startsWith('table-level') && <p>Số bản ghi được xét: {fmtInt(check.assessed_count)}</p>}
                  {check.message && <p>{check.message}</p>}
                </li>
              ))}
            </ul>
          </>
        )}

        <h3>Truy xuất nguồn gốc dữ liệu</h3>
        {lineage.error && <p className="error">Không tải được thông tin nguồn gốc: {lineage.error}</p>}
        {lineage.loading && isSelected && <p className="muted">Đang tải thông tin nguồn gốc…</p>}
        {!lineage.loading && isSelected && tableLineage && !tableLineage.available && (
          <p className="muted">{tableLineage.reason ?? 'Chưa có thông tin truy xuất nguồn gốc cho bảng này.'}</p>
        )}
        {isSelected && !lineage.loading && tableLineage?.available && (
          <div className="catalog-lineage">
            <section className="catalog-lineage-group">
              <strong>Nguồn / bảng đầu vào</strong>
              {tableLineage.upstream.length ? (
                <div className="catalog-lineage-nodes">
                  {tableLineage.upstream.map((node) => (
                    <button key={node.unique_id} type="button" className="catalog-lineage-node" onClick={() => openLineageNode(node)} disabled={!node.schema_name || !node.table_name}>
                      <code>{node.name}</code><span>{resourceLabel(node.resource_type)}</span>
                    </button>
                  ))}
                </div>
              ) : <p className="muted">Không có quan hệ đầu vào trực tiếp trong manifest.</p>}
            </section>
            <span className="catalog-lineage-arrow" aria-hidden="true">→</span>
            <section className="catalog-lineage-group catalog-lineage-focus">
              <strong>Bảng đang xem</strong>
              <button type="button" className="catalog-lineage-node current" disabled aria-current="true">
                <code>{tableName}</code><span>Bảng được chọn</span>
              </button>
            </section>
            <span className="catalog-lineage-arrow" aria-hidden="true">→</span>
            <section className="catalog-lineage-group">
              <strong>Bảng / mô hình đầu ra</strong>
              {tableLineage.downstream.length ? (
                <div className="catalog-lineage-nodes">
                  {tableLineage.downstream.map((node) => (
                    <button key={node.unique_id} type="button" className="catalog-lineage-node" onClick={() => openLineageNode(node)} disabled={!node.schema_name || !node.table_name}>
                      <code>{node.name}</code><span>{resourceLabel(node.resource_type)}</span>
                    </button>
                  ))}
                </div>
              ) : <p className="muted">Không có quan hệ đầu ra trực tiếp trong manifest.</p>}
            </section>
            {tableLineage.generated_at && <p className="catalog-section-note">Manifest được tạo lúc {fmtDateTime(tableLineage.generated_at)}.</p>}
          </div>
        )}
      </div>
    );
  };

  return (
    <>
      <h1>Danh mục dữ liệu</h1>
      <p className="lede">
        Tra cứu siêu dữ liệu của các bảng và khung nhìn trong kho dữ liệu. Bấm vào một hàng để mở chi tiết ngay bên dưới; bấm lại để thu gọn.
      </p>
      <FilterBar
        filters={[
          {
            param: 'schema',
            label: 'Tầng dữ liệu',
            options: [{ value: '', label: 'Tất cả tầng' }, ...SCHEMAS.map((name) => ({ value: name, label: LAYER_LABELS[name] }))],
          },
        ]}
      />

      <ChartCard title="Các bảng và khung nhìn" meta={tables.data?.meta} rows={exportRows} csvName="danh_muc_du_lieu.csv">
        <DataTable
          rows={tables.data?.data ?? []}
          rowKey={(table) => `${table.schema_name}.${table.table_name}`}
          selectedKey={selected}
          onRowClick={toggleTable}
          expandedRow={expandedDetails}
          columns={[
            { key: 'expand', header: '', render: (table) => <span className="catalog-expand-icon" aria-hidden="true">{selected === `${table.schema_name}.${table.table_name}` ? '▾' : '▸'}</span> },
            { key: 'name', header: 'Bảng', render: (table) => <code>{`${table.schema_name}.${table.table_name}`}</code> },
            { key: 'kind', header: 'Loại', render: (table) => objectLabel(table.kind) },
            { key: 'columns', header: 'Số trường', numeric: true, render: (table) => fmtInt(table.column_count) },
            { key: 'rows', header: 'Số bản ghi', numeric: true, render: (table) => fmtInt(table.row_count) },
            { key: 'profiled', header: 'Thống kê gần nhất', render: (table) => fmtDateTime(table.profiled_at) },
            { key: 'quality-status', header: 'Trạng thái', render: (table) => {
              const status = tableQualityStatus(`${table.schema_name}.${table.table_name}`);
              return <StatusBadge tone={status.tone}>{status.label}</StatusBadge>;
            } },
            { key: 'comment', header: 'Mô tả', render: (table) => <span className="clamp">{table.comment ?? NO_COMMENT}</span> },
          ]}
        />
      </ChartCard>
    </>
  );
}
