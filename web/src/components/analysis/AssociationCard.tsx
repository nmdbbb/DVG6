import { useMemo } from 'react';
import { apiGet, type ApiResponse } from '../../api/client';
import { fmtInt } from '../../lib/format';
import { fmtDec, fmtP, V_SCALE_MAX, varLabel } from '../../lib/analysisLabels';
import { useApi } from '../../lib/useApi';
import { ChartCard } from '../ChartCard';
import { type Column, DataTable } from '../DataTable';
import { EmptyResult } from './EmptyResult';

type Row = ApiResponse<'/analysis/association'>['data'][number];

function VBar({ v }: { v: number | null }) {
  if (v == null) return <span className="muted">—</span>;
  const pct = Math.min(v / V_SCALE_MAX, 1) * 100;
  return (
    <div className="vbar" title={`V = ${fmtDec(v, 3)} (thang 0 đến ${fmtDec(V_SCALE_MAX, 1)})`}>
      <span className="vbar-track" aria-hidden="true">
        <span className="vbar-fill" style={{ width: `${pct}%` }} />
      </span>
      <span className="vbar-num">{fmtDec(v, 3)}</span>
    </div>
  );
}

const COLUMNS: Column<Row>[] = [
  {
    key: 'pair',
    header: 'Cặp biến',
    render: (r) => `${varLabel(r.var_a)} × ${varLabel(r.var_b)}`,
    sortValue: (r) => r.pair_label,
  },
  { key: 'chi2', header: 'χ²', numeric: true, render: (r) => fmtDec(r.chi2, 1), sortValue: (r) => r.chi2 },
  { key: 'df', header: 'df', numeric: true, render: (r) => fmtInt(r.df), sortValue: (r) => r.df },
  { key: 'p', header: 'p-value', numeric: true, render: (r) => fmtP(r.p_value), sortValue: (r) => r.p_value },
  { key: 'n', header: 'n (báo cáo)', numeric: true, render: (r) => fmtInt(r.n), sortValue: (r) => r.n },
  {
    key: 'v',
    header: 'Cramér’s V',
    render: (r) => <VBar v={r.cramers_v} />,
    sortValue: (r) => r.cramers_v,
  },
];

export function AssociationCard() {
  const res = useApi(() => apiGet('/analysis/association'), 'analysis:association');
  const rows = useMemo(() => res.data?.data ?? [], [res.data]);
  const ns = rows.map((r) => r.n);
  const lowCells = rows.filter((r) => (r.expected_cells_below_5 ?? 0) > 0);
  const empty = !!res.data && rows.length === 0;

  return (
    <ChartCard
      title="Liên hệ giữa hồ sơ triệu chứng và các biến phân loại"
      subtitle={`Kiểm định chi-square độc lập trên toàn bộ tập dữ liệu. Mẫu số mỗi hàng: n báo cáo trong bảng chéo của cặp biến đó (báo cáo UNKNOWN ở biến tương ứng bị loại nếu notebook loại). Thanh Cramér’s V theo thang 0 đến ${fmtDec(V_SCALE_MAX, 1)}; giá trị lớn hơn được vẽ đầy thanh.`}
      n={rows.length ? `${fmtInt(Math.min(...ns))}–${fmtInt(Math.max(...ns))} báo cáo, tùy cặp biến` : undefined}
      meta={res.data?.meta}
      rows={rows}
      csvName="phantich_lienhe_chi_binh_phuong.csv"
      state={{ loading: res.loading, error: res.error }}
      notes={[
        'Cách đọc V: 0 là không có liên hệ, V càng lớn liên hệ càng mạnh. Với n lớn, p-value gần như luôn rất nhỏ, nên hãy đọc độ mạnh qua V, không chỉ qua p-value.',
        'Liên hệ thống kê, không phải quan hệ nhân quả.',
      ]}
      warnings={[
        lowCells.length > 0 &&
          `${lowCells.length} cặp có ô tần suất kỳ vọng dưới 5 (${lowCells.map((r) => varLabel(r.var_a)).join(', ')}); kết quả chi-square của các cặp này kém tin cậy.`,
      ]}
    >
      {res.loading && !res.data ? (
        <div className="skeleton" aria-label="Đang tải" />
      ) : empty ? (
        <EmptyResult what="kết quả kiểm định chi-square (A3)" notebook="notebook 03_correlation_all_symptoms" />
      ) : (
        <DataTable rows={rows} columns={COLUMNS} rowKey={(r) => r.pair_label} defaultSort={{ key: 'v', dir: 'desc' }} />
      )}
    </ChartCard>
  );
}
