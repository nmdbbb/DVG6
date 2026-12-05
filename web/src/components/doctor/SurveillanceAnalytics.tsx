import { useState } from 'react';
import { Link } from 'react-router-dom';
import { apiGet, type ApiResponse } from '../../api/client';
import type { AnyFilterDef } from '../FilterBar';
import { EdaBars } from '../explore/EdaBars';
import type { ReactNode } from 'react';
import { StatCard } from '../StatCard';
import type { SharedQuery } from '../../lib/exploreFilters';
import { fmtPctPts, valueLabel } from '../../lib/exploreLabels';
import { fmtInt } from '../../lib/format';
import { symptomLabel } from '../../lib/symptom_vi';
import { useApi } from '../../lib/useApi';

type Profile = ApiResponse<'/surveillance/clinical-profile'>['data'];
type ReportLink = (patch: Partial<SharedQuery>) => { pathname: string; search: string };

const MISSING_LABEL: Record<string, string> = {
  age: 'Tuổi', sex: 'Giới tính', state: 'Bang hoặc lãnh thổ',
  onset: 'Mốc thời gian khởi phát hợp lệ', recovery: 'Tình trạng hồi phục',
  lot: 'Mã lô của ít nhất một dòng vắc xin COVID-19', lab: 'Thông tin xét nghiệm',
  narrative: 'Mô tả sự việc',
};

export const EXTRA_FILTERS: AnyFilterDef[] = [
  ...([
    ['vaccine_type', 'Loại vắc xin'],
    ['dose_series', 'Mũi tiêm'],
    ['lot', 'Mã lô'],
    ['state_code', 'Bang hoặc lãnh thổ'],
  ] as const).map(([dimension, label]): AnyFilterDef => ({
    param: dimension, label, kind: 'combobox',
    placeholder: 'Tất cả',
    valueLabel: (v) => valueLabel(dimension, v),
    fetchOptions: async (q) => {
      const options = await apiGet('/surveillance/filter-options/{dimension}', {
        path: { dimension }, query: { q: q || undefined },
      });
      return options.data.map(({ value }) => ({ value, label: valueLabel(dimension, value) }));
    },
  })),
  {
    param: 'severity', label: 'Mức độ nghiêm trọng',
    options: [{ value: '', label: 'Tất cả' }, { value: 'serious', label: 'Có cờ nghiêm trọng' },
      { value: 'other', label: 'Không có cờ nghiêm trọng' }],
  },
  {
    param: 'recovery', label: 'Hồi phục',
    options: [{ value: '', label: 'Tất cả' }, { value: 'Y', label: 'Có ghi nhận hồi phục' },
      { value: 'N', label: 'Ghi nhận chưa hồi phục' }, { value: 'UNKNOWN', label: 'Chưa rõ hoặc thiếu' }],
  },
];

function fraction(n: number, d: number) {
  return `${fmtInt(n)} / ${fmtInt(d)} · ${fmtPctPts(d ? 100 * n / d : null)}`;
}

export function CohortProfile({ data, query, reportLink, showCompleteness = true }: {
  data: Profile; query: SharedQuery; reportLink: ReportLink; showCompleteness?: boolean;
}) {
  const rows = data.strata;
  const columns = [
    { title: 'Nhập viện', outcome: 'hospitalized' },
    { title: 'Tử vong', outcome: 'death' },
  ] as const;
  return (
    <>
      <section className="card surveillance-section">
        <h2>Kết cục theo mức độ nghiêm trọng</h2>
        <p className="muted">Nhóm nghiêm trọng có ít nhất một cờ nhập viện, đe dọa tính mạng, khuyết tật hoặc tử vong. Mỗi hàng hiển thị số ghi nhận trên tổng báo cáo trong nhóm.</p>
        {!rows.length ? <p>Không có báo cáo trong phạm vi này.</p> :
          <div className="surveillance-table-scroll"><table>
            <thead><tr><th scope="col">Nhóm</th><th scope="col">Báo cáo</th>
              {columns.map(({ title }) => <th key={title} scope="col">{title}</th>)}
              <th scope="col">Hồi phục</th><th scope="col">Chưa hồi phục</th><th scope="col">Thiếu hoặc chưa rõ</th>
            </tr></thead>
            <tbody>{rows.map((row) => (
              <tr key={row.severity}>
                <th scope="row">{row.severity === 'serious' ? 'Có cờ nghiêm trọng' : 'Không có cờ nghiêm trọng'}</th>
                <td><Link to={reportLink({ severity: row.severity })}>{fmtInt(row.reports)}</Link></td>
                {columns.map(({ outcome }) => (
                  <td key={outcome}>{query.outcome && query.outcome !== outcome ? fraction(row[outcome], row.reports) :
                    <Link to={reportLink({ severity: row.severity, outcome })}>{fraction(row[outcome], row.reports)}</Link>}</td>
                ))}
                {([
                  ['Y', row.recovered], ['N', row.not_recovered], ['UNKNOWN', row.recovery_unknown],
                ] as const).map(([recovery, count]) => (
                  <td key={recovery}>{query.recovery && query.recovery !== recovery ? fraction(count, row.reports) :
                    <Link to={reportLink({ severity: row.severity, recovery })}>{fraction(count, row.reports)}</Link>}</td>
                ))}
              </tr>
            ))}</tbody>
          </table></div>}
      </section>
      {showCompleteness && <DataCompleteness data={data} />}
    </>
  );
}

export function DataCompleteness({ data, className = 'card surveillance-section', heading = 'h2' }: {
  data: Profile; className?: string; heading?: 'h2' | 'h3';
}) {
  const Heading = heading;
  const rows = [...data.missing].sort((a, b) => b.missing - a.missing);
  return <section className={className}>
    <Heading>Độ đầy đủ dữ liệu</Heading>
    <p className="muted">Tỷ lệ báo cáo thiếu giá trị hợp lệ theo từng trường trên {fmtInt(data.reports)} báo cáo. Một báo cáo có thể thiếu nhiều trường.</p>
    {data.reports > 0 && rows.length ? <>
      <EdaBars title="Tỷ lệ dữ liệu thiếu trong kỳ đang xem" rows={rows.map(({ field, missing }) => ({
        label: MISSING_LABEL[field] ?? field,
        axisLabel: field === 'lot' ? 'Mã lô vắc xin' : field === 'onset' ? 'Mốc khởi phát hợp lệ' : undefined,
        value: 100 * missing / data.reports,
        detail: `${fmtInt(missing)} / ${fmtInt(data.reports)} báo cáo`,
      }))} unit="percentage" axisName="Tỷ lệ báo cáo thiếu" max={100} />
      <details className="eda-details">
        <summary>Xem bảng độ đầy đủ dữ liệu</summary>
        <div className="eda-table"><table aria-label="Số liệu độ đầy đủ dữ liệu trong kỳ">
          <thead><tr><th scope="col">Trường dữ liệu</th><th scope="col">Số thiếu / Tổng</th><th scope="col">Tỷ lệ thiếu</th></tr></thead>
          <tbody>{rows.map(({ field, missing }) => (
            <tr key={field}><th scope="row">{MISSING_LABEL[field] ?? field}</th>
              <td>{fmtInt(missing)} / {fmtInt(data.reports)}</td><td>{fmtPctPts(100 * missing / data.reports)}</td></tr>
          ))}</tbody>
        </table></div>
      </details>
    </> : <p>Không có số liệu độ đầy đủ trong phạm vi này.</p>}
  </section>;
}

function MatrixTable({ query, reportLink }: { query: SharedQuery; reportLink: ReportLink }) {
  const result = useApi(() => apiGet('/surveillance/vaccine-matrix', { query }), `matrix:${JSON.stringify(query)}`);
  if (result.loading) return <p role="status">Đang tải ma trận…</p>;
  if (result.error) return <p role="alert" className="error">{result.error}</p>;
  const rows = result.data?.data ?? [];
  if (!rows.length) return <p>Không có báo cáo trong phạm vi này.</p>;
  const products = [...new Set(rows.map(({ product }) => product))];
  const terms = [...new Set(rows.map(({ symptom }) => symptom))];
  const byProduct = new Map(rows.map((r) => [JSON.stringify([r.product, r.symptom]), r]));
  const maxShare = Math.max(0.0001, ...rows.map((r) => r.reports / r.denominator));
  return (
    <div className="surveillance-table-scroll"><table>
      <thead><tr><th scope="col">Biến cố</th>{products.map((product) =>
        <th key={product} scope="col">{valueLabel('product', product)}</th>)}</tr></thead>
      <tbody>{terms.map((symptom) => (
        <tr key={symptom}><th scope="row">{symptomLabel(symptom)}</th>
          {products.map((product) => {
            const r = byProduct.get(JSON.stringify([product, symptom]));
            return r ? (
              <td key={product} style={{ backgroundColor: `color-mix(in srgb, var(--accent) ${22 * r.reports / r.denominator / maxShare}%, transparent)` }}>
                <Link to={reportLink({ product, symptom, exclude_product: undefined })}>{fraction(r.reports, r.denominator)}</Link>
              </td>
            ) : <td key={product}>—</td>;
          })}
        </tr>
      ))}</tbody>
    </table></div>
  );
}

export function VaccineMatrix({ query, reportLink }: { query: SharedQuery; reportLink: ReportLink }) {
  const [loaded, setLoaded] = useState(false);
  return (
    <details className="card surveillance-section" onToggle={(e) => { if (e.currentTarget.open) setLoaded(true); }}>
      <summary>Ma trận sản phẩm vắc xin × biến cố</summary>
      <p className="muted">Tối đa 8 sản phẩm và 8 biến cố có nhiều báo cáo nhất. Mỗi ô là số báo cáo có biến cố trên tổng báo cáo của sản phẩm. Cùng một báo cáo có thể liệt kê nhiều sản phẩm.</p>
      {loaded && <MatrixTable key={JSON.stringify(query)} query={query} reportLink={reportLink} />}
    </details>
  );
}

export function IndicatorCards({ query, signalsLink, reviewsLink }: {
  query: SharedQuery; signalsLink: ReturnType<ReportLink>; reviewsLink: ReturnType<ReportLink>;
}) {
  const result = useApi(() => apiGet('/surveillance/review-indicators', { query }), JSON.stringify(query));
  const data = result.data?.data;
  const linkValue = (n: number | null | undefined, to: ReturnType<ReportLink>): ReactNode =>
    n == null ? '—' : <Link to={to}>{fmtInt(n)}</Link>;

  return <>
    <StatCard label="Tín hiệu mới trong phạm vi" value={linkValue(data?.new, signalsLink)}
      hint={data?.marked == null ? 'Cần đủ cả hai kỳ để sàng lọc'
        : `${fmtInt(data.marked)} mục đạt ngưỡng · ${query.recv_from || query.recv_to ? 'theo kỳ đã chọn' : '28 ngày cuối dữ liệu'}`}
      loading={result.loading} error={result.error} />
    <StatCard label="Hồ sơ đang xử lý" value={linkValue(data?.active, reviewsLink)}
      hint="Đang rà soát hoặc theo dõi tiếp của tài khoản" loading={result.loading} error={result.error} />
  </>;
}
