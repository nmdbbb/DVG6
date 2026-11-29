import { useMemo } from 'react';
import { useSearchParams } from 'react-router-dom';
import { apiGet, type ApiResponse } from '../../api/client';
import { fmtInt } from '../../lib/format';
import { fmtDec, fmtShare } from '../../lib/analysisLabels';
import { useApi } from '../../lib/useApi';
import { ChartCard } from '../ChartCard';
import { type Column, DataTable } from '../DataTable';
import { EmptyResult } from './EmptyResult';

type Row = ApiResponse<'/analysis/rules'>['data'][number];

const LIMIT = 500;
const SUPPORT_OPTIONS = ['0.02', '0.05', '0.1', '0.2'];
const LIFT_OPTIONS = ['1.5', '2', '3', '5'];

const COLUMNS: Column<Row>[] = [
  { key: 'a', header: 'Nếu có A', render: (r) => r.antecedent, sortValue: (r) => r.antecedent },
  { key: 'b', header: 'Thì có B', render: (r) => r.consequent, sortValue: (r) => r.consequent },
  { key: 'support', header: 'Support', numeric: true, render: (r) => fmtShare(r.support), sortValue: (r) => r.support },
  {
    key: 'confidence',
    header: 'Confidence',
    numeric: true,
    render: (r) => fmtShare(r.confidence, 1),
    sortValue: (r) => r.confidence,
  },
  { key: 'lift', header: 'Lift', numeric: true, render: (r) => fmtDec(r.lift, 2), sortValue: (r) => r.lift },
  { key: 'n', header: 'Số báo cáo', numeric: true, render: (r) => fmtInt(r.n_reports), sortValue: (r) => r.n_reports },
];

export function RulesCard() {
  const [params, setParams] = useSearchParams();
  const minSupport = params.get('ms') ?? '';
  const minLift = params.get('ml') ?? '';
  const set = (key: string, value: string) =>
    setParams(
      (p) => {
        const next = new URLSearchParams(p);
        if (value) next.set(key, value);
        else next.delete(key);
        return next;
      },
      { replace: true },
    );

  const res = useApi(
    () =>
      apiGet('/analysis/rules', {
        query: {
          min_support: minSupport ? Number(minSupport) : undefined,
          min_lift: minLift ? Number(minLift) : undefined,
          limit: LIMIT,
        },
      }),
    `analysis:rules:${minSupport}:${minLift}`,
  );
  const rows = useMemo(() => res.data?.data ?? [], [res.data]);
  const first = rows[0];
  const filtered = !!(minSupport || minLift);
  const nothingAtAll = !!res.data && rows.length === 0 && !filtered;

  const controls = (
    <>
      <label>
        Support tối thiểu
        <select value={minSupport} onChange={(e) => set('ms', e.target.value)}>
          <option value="">Tất cả</option>
          {SUPPORT_OPTIONS.map((v) => (
            <option key={v} value={v}>
              ≥ {fmtShare(Number(v), 0)}
            </option>
          ))}
        </select>
      </label>
      <label>
        Lift tối thiểu
        <select value={minLift} onChange={(e) => set('ml', e.target.value)}>
          <option value="">Tất cả</option>
          {LIFT_OPTIONS.map((v) => (
            <option key={v} value={v}>
              ≥ {fmtDec(Number(v), 1)}
            </option>
          ))}
        </select>
      </label>
    </>
  );

  return (
    <ChartCard
      title="Triệu chứng thường xuất hiện cùng nhau (luật kết hợp)"
      subtitle={
        first
          ? `Luật “nếu báo cáo có A thì cũng có B” trên toàn bộ tập dữ liệu. Mẫu số của support: ${fmtInt(first.n_total_reports)} báo cáo. Confidence: trong các báo cáo có A, tỷ lệ có B. Lift lớn hơn 1: A và B cùng xuất hiện nhiều hơn kỳ vọng nếu độc lập.`
          : 'Luật “nếu báo cáo có A thì cũng có B” trên toàn bộ tập dữ liệu. Support tính trên tổng số báo cáo; confidence: trong các báo cáo có A, tỷ lệ có B.'
      }
      n={first ? `${fmtInt(first.n_total_reports)} báo cáo; ${fmtInt(rows.length)} luật đang hiện` : undefined}
      meta={res.data?.meta}
      rows={rows}
      csvName="phantich_luat_ket_hop.csv"
      state={{ loading: res.loading, error: res.error }}
      controls={nothingAtAll ? undefined : controls}
      notes={[
        first && `Khai thác với support tối thiểu ${fmtShare(first.min_support, 1)}: luật dưới ngưỡng này không có trong kết quả.`,
        'Đồng xuất hiện trong báo cáo, không phải quan hệ nhân quả.',
      ]}
      warnings={[rows.length >= LIMIT && `Chỉ hiện ${fmtInt(LIMIT)} luật có lift cao nhất; hãy tăng ngưỡng để thu hẹp.`]}
    >
      {res.loading && !res.data ? (
        <div className="skeleton" aria-label="Đang tải" />
      ) : nothingAtAll ? (
        <EmptyResult what="luật kết hợp (A5)" notebook="notebook 05_arm" />
      ) : (
        <DataTable
          rows={rows}
          columns={COLUMNS}
          rowKey={(r) => `${r.antecedent}→${r.consequent}`}
          defaultSort={{ key: 'lift', dir: 'desc' }}
          pageSize={15}
          empty="Không có luật nào đạt ngưỡng đang chọn. Hạ support hoặc lift tối thiểu."
        />
      )}
    </ChartCard>
  );
}
