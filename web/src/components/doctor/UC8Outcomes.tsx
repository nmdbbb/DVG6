import { useState } from 'react';
import { useAuth } from '../../lib/auth';
import { Link } from 'react-router-dom';
import { ApiError, apiGet } from '../../api/client';
import type { components } from '../../api/schema';
import { fmtPctPts, fmtRange, valueLabel } from '../../lib/exploreLabels';
import { fmtInt } from '../../lib/format';
import { UC8_OUTCOME_LABEL } from '../../lib/uc8Labels';
import { useApi } from '../../lib/useApi';
import type { PageQuery } from '../explore/context';
import { UC8Live } from './UC8Live';
import { UC8Monitor, UC8Requests } from './UC8Monitor';
import '../../uc8.css';

type Overview = components['schemas']['UC8Overview'];
type Confusion = components['schemas']['UC8Confusion'];

const GROUPS = { age_group: 'Nhóm tuổi', sex: 'Giới tính', manufacturer: 'Hãng vắc xin' } as const;
const FEATURES = {
  age_group: 'Nhóm tuổi',
  sex: 'Giới tính',
  manufacturer: 'Hãng vắc xin',
  dose: 'Liều ghi nhận',
  onset_group: 'Ngày từ tiêm đến khởi phát',
  symptom_group: 'Số thuật ngữ triệu chứng',
} as const;

function proportion(n: number, total: number) {
  return total ? 100 * n / total : null;
}

function formatEstimate(x: number, digits = 2) {
  return x.toLocaleString('vi-VN', { minimumFractionDigits: digits, maximumFractionDigits: digits });
}

function bandOrder(value: string) {
  const start = Number.parseInt(value, 10);
  return Number.isNaN(start) ? Number.MAX_SAFE_INTEGER : start;
}

function intervalValue(feature: keyof typeof FEATURES, raw: string) {
  if (raw === 'MULTIPLE') return 'Nhiều giá trị';
  if (raw === 'UNKNOWN') return 'Không rõ';
  if (feature === 'age_group' || feature === 'sex' || feature === 'manufacturer') {
    return valueLabel(feature, raw);
  }
  return raw;
}

function CountRows({ label, rows }: {
  label: string;
  rows: { name: string; count: number; total: number }[];
}) {
  return <div className="surveillance-table-scroll"><table className="uc8-table" aria-label={label}>
    <thead><tr><th scope="col">{label}</th><th scope="col">Có cờ / Tổng</th><th scope="col">Tỷ trọng</th></tr></thead>
    <tbody>{rows.map(({ name, count, total }) => <tr key={name}>
      <th scope="row">{name}</th>
      <td>{fmtInt(count)} / {fmtInt(total)}</td>
      <td className="uc8-bar-cell"><strong>{fmtPctPts(proportion(count, total))}</strong>
        <span className="uc8-count-track" aria-hidden="true">
          <span style={{ width: `${proportion(count, total) ?? 0}%` }} />
        </span>
      </td>
    </tr>)}</tbody>
  </table></div>;
}

function GroupBreakdown({ overview }: { overview: Overview }) {
  const [group, setGroup] = useState<keyof typeof GROUPS>('age_group');
  const rows = (overview.groups[group] ?? []).map((row) => ({
    name: row.label === 'MULTIPLE' ? 'Nhiều hãng' : valueLabel(group, row.label), count: row.serious, total: row.reports,
  }));
  if (group === 'age_group') rows.sort((a, b) => bandOrder(a.name) - bandOrder(b.name));
  return <section className="card surveillance-section">
    <div className="uc8-head"><div><h3>Tỷ trọng có cờ theo nhóm</h3>
      <p className="muted">Mẫu số của mỗi dòng là số báo cáo trong chính nhóm đó. Thanh dùng thang 0–100%.</p></div>
      <label className="uc8-choice">Phân theo
        <select value={group} onChange={(event) => setGroup(event.target.value as keyof typeof GROUPS)}>
          {Object.entries(GROUPS).map(([key, title]) => <option key={key} value={key}>{title}</option>)}
        </select>
      </label>
    </div>
    <CountRows label={GROUPS[group]} rows={rows} />
    <details className="eda-details uc8-disclosure">
      <summary>Xem từng cờ kết cục</summary>
      <p className="muted">Một báo cáo có thể mang nhiều cờ. Các số dưới đây có thể chồng lấp.</p>
      <CountRows label="Cờ kết cục" rows={overview.flags.map(({ flag, reports }) => ({
        name: UC8_OUTCOME_LABEL[flag], count: reports, total: overview.reports,
      }))} />
    </details>
  </section>;
}

function OddsPanel({ overview }: { overview: Overview }) {
  const [feature, setFeature] = useState<keyof typeof FEATURES>('age_group');
  const rows = overview.odds_ratios.filter((row) => row.feature === feature);
  if (feature === 'age_group' || feature === 'dose' || feature === 'onset_group' || feature === 'symptom_group') {
    rows.sort((a, b) => bandOrder(a.category) - bandOrder(b.category));
  }
  const low = Math.min(0, ...rows.map((row) => Math.log(row.ci95_low))) - 0.15;
  const high = Math.max(0, ...rows.map((row) => Math.log(row.ci95_high))) + 0.15;
  const position = (x: number) => `${100 * (Math.log(x) - low) / (high - low)}%`;
  return <section className="card surveillance-section">
    <div className="uc8-head"><div><h3>Yếu tố liên quan trong mô hình</h3>
      <p className="muted">Odds ratio hiệu chỉnh và khoảng tin cậy 95% từ {fmtInt(overview.train_reports)} báo cáo huấn luyện.</p></div>
      <label className="uc8-choice">Đặc điểm
        <select value={feature} onChange={(event) => setFeature(event.target.value as keyof typeof FEATURES)}>
          {Object.entries(FEATURES).map(([key, title]) => <option key={key} value={key}>{title}</option>)}
        </select>
      </label>
    </div>
    <p className="uc8-note">Các ước lượng dùng tập huấn luyện cố định. Bộ lọc trên trang áp dụng cho thống kê báo cáo và nhóm test đang xem.</p>
    {rows.length > 0 && <>
      <div className="uc8-forest-caption"><span>Nhóm tham chiếu <strong>{intervalValue(feature, rows[0].reference)}</strong></span>
        <span>Vạch đứt ở OR = 1</span></div>
      <div className="surveillance-table-scroll"><table className="uc8-table uc8-odds" aria-label="Odds ratio hiệu chỉnh">
        <thead><tr><th scope="col">{FEATURES[feature]}</th><th scope="col">Ước lượng · thang log</th>
          <th scope="col">OR (KTC 95%)</th><th scope="col">Báo cáo train</th></tr></thead>
        <tbody>{rows.map((row) => <tr key={row.category}>
          <th scope="row">{intervalValue(feature, row.category)}</th>
          <td><span className="uc8-forest-track" aria-hidden="true">
            <i className="uc8-forest-zero" style={{ left: position(1) }} />
            <i className="uc8-ci" style={{ left: position(row.ci95_low), right: `calc(100% - ${position(row.ci95_high)})` }} />
            <i className="uc8-estimate" style={{ left: position(row.odds_ratio) }} />
          </span></td>
          <td><strong>{formatEstimate(row.odds_ratio)}</strong><small>{formatEstimate(row.ci95_low)}–{formatEstimate(row.ci95_high)}</small></td>
          <td>{fmtInt(row.train_reports)}</td>
        </tr>)}</tbody>
      </table></div>
    </>}
    <details className="eda-details uc8-disclosure"><summary>Cách đọc odds ratio</summary>
      <p className="muted">OR lớn hơn 1 cho thấy odds mang cờ nghiêm trọng cao hơn nhóm tham chiếu sau khi hiệu chỉnh các biến trong mô hình. Khoảng tin cậy chứa 1 thể hiện mức độ bất định về chiều liên hệ. OR là thước đo liên hệ trong báo cáo VAERS.</p>
    </details>
  </section>;
}

function TestPanel({ overview }: { overview: Overview }) {
  const test = overview.test;
  const matrix: Confusion = overview.filtered_test;
  const n = matrix.tp + matrix.fp + matrix.fn + matrix.tn;
  return <details className="card surveillance-section uc8-disclosure">
    <summary>Kiểm định mô hình</summary>
    <p className="muted">Logistic Regression · phiên bản {overview.version}. Tập test theo ngày nhận {fmtRange(test.first_received, test.last_received)}.</p>
    <dl className="uc8-tests">
      <div><dt>Báo cáo test</dt><dd>{fmtInt(test.reports)}</dd></div>
      <div><dt>PR-AUC (AP)</dt><dd>{formatEstimate(test.average_precision, 3)}</dd></div>
      <div><dt>ROC-AUC</dt><dd>{formatEstimate(test.roc_auc, 3)}</dd></div>
      <div><dt>F1</dt><dd>{formatEstimate(test.f1, 3)}</dd></div>
      <div><dt>Precision</dt><dd>{fmtPctPts(test.precision * 100)}</dd></div>
      <div><dt>Recall</dt><dd>{fmtPctPts(test.recall * 100)}</dd></div>
    </dl>
    <p className="uc8-note">Tỷ lệ báo cáo có cờ trên toàn tập test là {fmtPctPts(test.prevalence * 100)}. Ngưỡng phân loại {overview.threshold.toLocaleString('vi-VN', { maximumFractionDigits: 3 })} được chọn trên {fmtInt(overview.validation_reports)} báo cáo validation.</p>
    <h4>Ma trận nhầm lẫn trong phần tập test đang lọc</h4>
    {n > 0 ? <div className="surveillance-table-scroll"><table className="uc8-table" aria-label="Ma trận nhầm lẫn theo bộ lọc">
      <caption>{fmtInt(n)} báo cáo thuộc tập test và khớp bộ lọc</caption>
      <thead><tr><th scope="col">Cờ ghi trong VAERS</th><th scope="col">Model gắn cờ</th><th scope="col">Model không gắn cờ</th></tr></thead>
      <tbody><tr><th scope="row">Có cờ</th><td>{fmtInt(matrix.tp)}</td><td>{fmtInt(matrix.fn)}</td></tr>
        <tr><th scope="row">Không thấy cờ</th><td>{fmtInt(matrix.fp)}</td><td>{fmtInt(matrix.tn)}</td></tr></tbody>
    </table></div> : <p className="muted">Phạm vi lọc hiện tại nằm ngoài tập test hoặc không có báo cáo test phù hợp.</p>}
  </details>;
}

export function UC8Outcomes({ query }: { query: PageQuery }) {
  const { session } = useAuth();
  // Chưa có gói kiểm định UC8 (503): dùng trực tiếp trọng số mô hình mà worker đang nạp.
  const response = useApi(() => apiGet('/surveillance/uc8', { query }).catch((cause: unknown) => {
    if (cause instanceof ApiError && cause.status === 503) return null;
    throw cause;
  }), JSON.stringify(query));
  if (response.loading) return <p role="status">Đang tải kết quả UC8…</p>;
  if (response.error) return <p role="alert" className="error">{response.error}</p>;
  if (response.data === null) return <UC8Live />;
  const overview = response.data?.data;
  if (!overview) return null;

  const reports = new URLSearchParams({
    view: 'reports', eda: 'UC8', report_origin: 'analysis', uc8_version: overview.version,
  });
  for (const [key, value] of Object.entries(query)) if (value) reports.set(key, value);
  const flagged = proportion(overview.serious, overview.reports);
  return <div className="uc8-layout">
    <section className="card surveillance-section uc8-overview">
      <div className="uc8-head"><div><h2>Báo cáo có kết cục nghiêm trọng</h2>
        <p className="muted">VAERS COVID-19 · Ngày nhận {fmtRange(overview.start, overview.end)}</p></div>
        {overview.serious > 0 && <Link className="btn-primary" to={{ pathname: '/doctor', search: reports.toString() }}>
          Mở {fmtInt(overview.serious)} báo cáo có cờ
        </Link>}
      </div>
      <dl className="uc8-stats">
        <div><dt>Báo cáo sau lọc</dt><dd>{fmtInt(overview.reports)}</dd></div>
        <div><dt>Có ít nhất một cờ nghiêm trọng</dt><dd>{fmtInt(overview.serious)}</dd></div>
        <div><dt>Tỷ trọng có cờ trong nhóm</dt><dd>{fmtPctPts(flagged)}</dd></div>
      </dl>
      {flagged != null && <div className="uc8-overview-track" aria-hidden="true"><span style={{ width: `${flagged}%` }} /></div>}
      <p className="uc8-note">Sáu cờ ghi nhận gồm nhập viện, kéo dài nằm viện, đe dọa tính mạng, khuyết tật, tử vong và dị tật bẩm sinh.</p>
      <p className="uc8-note">Tỷ trọng tính trên các báo cáo đã gửi. Việc ước tính nguy cơ ở người đã tiêm hoặc xác định nguyên nhân cần dữ liệu bổ sung.</p>
      {overview.reports === 0 && <p role="status">Không có báo cáo khớp bộ lọc trong dữ liệu UC8 {fmtRange(overview.source_start, overview.source_end)}.</p>}
    </section>
    {overview.reports > 0 && <GroupBreakdown overview={overview} />}
    <OddsPanel overview={overview} />
    <TestPanel overview={overview} />
    <UC8Monitor query={query} />
    {session?.role === 'doctor' && <UC8Requests query={query} version={overview.version} />}
  </div>;
}
