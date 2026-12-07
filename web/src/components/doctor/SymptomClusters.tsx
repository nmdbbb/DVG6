import { useEffect, useRef, useState } from 'react';
import { Link } from 'react-router-dom';
import { ApiError, apiGet } from '../../api/client';
import type { components } from '../../api/schema';
import type { SharedQuery } from '../../lib/exploreFilters';
import { fmtPctPts, fmtRange, valueLabel } from '../../lib/exploreLabels';
import { fmtInt } from '../../lib/format';
import { symptomDisplayName } from '../../lib/symptom_vi';
import { useApi } from '../../lib/useApi';
import { SymptomClusterMap } from './SymptomClusterMap';
import { Info } from '../Info';
import { CLUSTER_TERM_INFO } from '../../lib/termLabels';

type Cluster = components['schemas']['SymptomCluster'];
type Detail = components['schemas']['ClusterDetail'];
type ClusterPage = components['schemas']['SymptomClusterPage'];
type ReportLink = (id: string, dates: Pick<SharedQuery, 'recv_from' | 'recv_to'>) => { pathname: string; search: string };

function label(number: number) {
  if (number === -1) return 'Chưa xếp được cụm';
  if (number === -2) return 'Thiếu thuật ngữ để phân cụm';
  return `Cụm ${number}`;
}

function terms(cluster: Cluster, limit = 3) {
  return cluster.terms.slice(0, limit).map(({ term }) => symptomDisplayName(term)).join(' · ');
}

function pct(n: number, total: number) {
  return total ? 100 * n / total : 0;
}

function share(n: number, total: number) {
  return total ? fmtPctPts(pct(n, total), 1) : '—';
}

function MetricBar({ n, total, scale = total, reference = false }: {
  n: number; total: number; scale?: number; reference?: boolean;
}) {
  return <div className={reference ? 'cluster-metric cluster-metric-reference' : 'cluster-metric'}>
    <div className="cluster-metric-number"><strong>{share(n, total)}</strong><span>{fmtInt(n)} / {fmtInt(total)}</span></div>
    <span className="cluster-track" aria-hidden="true"><span style={{ width: `${pct(n, scale)}%` }} /></span>
  </div>;
}

function CohortSummary({ result }: { result: ClusterPage }) {
  const total = result.current.reports;
  const assigned = result.clusters.filter(({ number }) => number > 0);
  const counts = [
    { name: 'Đã vào cụm', count: assigned.reduce((sum, cluster) => sum + cluster.reports, 0), className: 'cluster-assigned',
      description: `${fmtInt(assigned.filter((cluster) => cluster.reports > 0).length)} cụm có báo cáo` },
    { name: 'Chưa xếp được cụm', count: result.clusters.find(({ number }) => number === -1)?.reports ?? 0, className: 'cluster-unassigned',
      description: 'Có đủ thuật ngữ, chưa thuộc một cụm rõ' },
    { name: 'Thiếu thuật ngữ', count: result.clusters.find(({ number }) => number === -2)?.reports ?? 0, className: 'cluster-insufficient',
      description: 'Có dưới hai thuật ngữ đủ điều kiện' },
  ];
  return <details className="card surveillance-section cluster-disclosure cluster-overview">
    <summary>Tổng quan phân cụm</summary>
    <div className="surveillance-section-head cluster-head">
      <p className="cluster-copy">Tìm các báo cáo có tổ hợp thuật ngữ MedDRA tương tự để chọn nhóm cần rà soát.</p>
      <span className="cluster-period">Mẫu thử · {fmtRange(result.pilot.start, result.pilot.end)}</span>
    </div>
    <div className="cluster-overview-scale"><strong>{fmtInt(total)} báo cáo sau lọc</strong>
      <span>Mẫu thử {fmtInt(result.pilot.reports)} / {fmtInt(result.population)} báo cáo trong kỳ</span>
    </div>
    {total > 0 && <div className="cluster-strip" aria-hidden="true">
      {counts.map((group) => <span key={group.name} className={group.className} style={{ flexGrow: group.count }} />)}
    </div>}
    <dl className="cluster-outcomes">{counts.map((group) => <div key={group.name} className={group.className}>
      <dt><span className="cluster-swatch" aria-hidden="true" />{group.name}</dt>
      <dd><strong>{fmtInt(group.count)}</strong><span>{share(group.count, total)}</span></dd>
      <dd className="cluster-caption">{group.description}</dd>
    </div>)}</dl>
  </details>;
}

function ClusterList({ result, focus, onSelect }: {
  result: ClusterPage; focus?: string; onSelect: (id: string) => void;
}) {
  const [limit, setLimit] = useState(8);
  const ranked = result.clusters.filter(({ number }) => number > 0);
  const other = result.clusters.filter(({ number }) => number < 0);
  const largest = Math.max(0, ...ranked.map(({ reports }) => reports));
  const previous = result.previous;
  const current = result.current;
  return <>
    <p className="cluster-copy">Kỳ đang xem {fmtRange(current.start, current.end)}. Chiều dài thanh so với cụm lớn nhất. Tỷ lệ bên cạnh tính trên toàn bộ mẫu sau lọc.</p>
    {previous && <p className="cluster-caption">Kỳ đối chiếu {fmtRange(previous.start, previous.end)} dùng cùng mô hình phân cụm.</p>}
    {ranked.length > 0 ? <>
      <div className="surveillance-table-scroll">
        <table className="cluster-table" aria-label="Danh sách cụm triệu chứng">
          <thead><tr><th scope="col">Cụm và thuật ngữ MedDRA đặc trưng<Info text={CLUSTER_TERM_INFO} /></th><th scope="col">Kỳ đang xem</th>
            {previous && <th scope="col">Kỳ trước</th>}<th scope="col" className="cluster-action-column">Chi tiết</th></tr></thead>
          <tbody>{ranked.slice(0, limit).map((cluster) => <tr key={cluster.id}
            className={focus === cluster.id ? 'cluster-selected' : undefined}>
            <th scope="row"><span className="cluster-id">{label(cluster.number)}</span>
              <span className="cluster-row-terms">{terms(cluster) || 'Chưa thấy thuật ngữ nổi bật trong phạm vi lọc'}</span>
            </th>
            <td><MetricBar n={cluster.reports} total={current.reports} scale={largest} /></td>
            {previous && <td className="cluster-past">{fmtInt(cluster.previous_reports ?? 0)} / {fmtInt(previous.reports)} · {share(cluster.previous_reports ?? 0, previous.reports)}</td>}
            <td><button type="button" className="btn-ghost" disabled={!cluster.reports}
              aria-pressed={focus === cluster.id} aria-label={`Xem ${label(cluster.number).toLowerCase()}`}
              onClick={() => onSelect(cluster.id)}>{focus === cluster.id ? 'Đang xem' : 'Xem cụm'}</button></td>
          </tr>)}</tbody>
        </table>
      </div>
      {ranked.length > limit && <button type="button" className="btn-ghost cluster-more" onClick={() => setLimit(limit + 12)}>
        Xem thêm cụm ({fmtInt(ranked.length - limit)})
      </button>}
    </> : <p className="cluster-copy">Phạm vi đang xem chưa có báo cáo được gán vào cụm.</p>}
    {other.some(({ reports }) => reports > 0) && <details className="cluster-other eda-details">
      <summary>Xem nhóm báo cáo ngoài các cụm</summary>
      <ul className="review-pairs">{other.filter(({ reports }) => reports > 0).map((cluster) => <li key={cluster.id}>
        <button type="button" className="btn-ghost" onClick={() => onSelect(cluster.id)}>{label(cluster.number)}</button>
        <span>{fmtInt(cluster.reports)} báo cáo · {share(cluster.reports, current.reports)}</span>
      </li>)}</ul>
    </details>}
  </>;
}

function Profile({ cluster, current, detail }: { cluster: Cluster; current: number; detail?: Detail | null }) {
  return <>
    {cluster.terms.length > 0 ? <>
      <p className="cluster-copy">Mỗi thanh là tỷ lệ báo cáo có thuật ngữ đó. Mẫu tham chiếu gồm toàn bộ báo cáo sau lọc, kể cả cụm đang xem. Một báo cáo có thể xuất hiện ở nhiều dòng.</p>
      <div className="surveillance-table-scroll">
        <table className="cluster-table cluster-profile-table" aria-label="Tần suất thuật ngữ trong cụm và trong mẫu">
          <thead><tr><th scope="col">Thuật ngữ MedDRA<Info text={CLUSTER_TERM_INFO} /></th>
            <th scope="col"><span className="cluster-head-dot cluster-in-group" aria-hidden="true" />Trong cụm</th>
            <th scope="col"><span className="cluster-head-dot cluster-in-sample" aria-hidden="true" />Toàn mẫu sau lọc</th>
          </tr></thead>
          <tbody>{cluster.terms.map((row) => <tr key={row.term}>
            <th scope="row"><span>{symptomDisplayName(row.term)}</span>
              {symptomDisplayName(row.term) !== row.term && <small className="cluster-caption cluster-original">{row.term}</small>}
            </th>
            <td><MetricBar n={row.reports} total={cluster.reports} /></td>
            <td><MetricBar n={row.sample_reports} total={current} reference /></td>
          </tr>)}</tbody>
        </table>
      </div>
    </> : <p className="cluster-copy">Phạm vi đang xem chưa có thuật ngữ đủ tần suất để mô tả nhóm.</p>}
    {detail && <details className="eda-details">
      <summary>Cơ cấu theo nhóm tuổi và hãng vắc xin</summary>
      <div className="surveillance-detail-grid">
        {([['age_group', 'Nhóm tuổi', detail.age_groups], ['manufacturer', 'Hãng vắc xin', detail.manufacturers]] as const)
          .map(([dimension, title, groups]) => <section key={dimension}><h3>{title}</h3>
            <ul className="review-pairs">{groups.map(({ label: value, reports }) => (
              <li key={value}><span>{valueLabel(dimension, value)}</span>
                <span>{fmtInt(reports)} / {fmtInt(cluster.reports)} · {share(reports, cluster.reports)}</span></li>
            ))}</ul>
          </section>)}
      </div>
      <p className="cluster-caption">Một báo cáo có thể ghi nhiều hãng vắc xin.</p>
    </details>}
  </>;
}

/** Không lọc theo ngày: luôn dùng toàn bộ mẫu của mô hình phân cụm đã công bố. */
export function SymptomClusters({ query, reportLink }: { query: SharedQuery; reportLink: ReportLink }) {
  const [focus, setFocus] = useState<string>();
  const profile = useRef<HTMLElement>(null);
  // Mô hình do quản trị viên huấn luyện và công bố; 503 = chưa công bố bản nào.
  const data = useApi(
    () => apiGet('/surveillance/symptom-clusters', { query: { ...query, focus } }).catch((cause: unknown) => {
      if (cause instanceof ApiError && cause.status === 503) return null;
      throw cause;
    }),
    JSON.stringify([query, focus]),
  );
  useEffect(() => {
    if (focus) profile.current?.focus();
  }, [focus]);
  if (!data.data && data.loading) return <p role="status">Đang tải cụm triệu chứng…</p>;
  if (data.error) return <p role="alert" className="error">{data.error}</p>;
  if (data.data === null) return <section className="card surveillance-section"><p>Chưa có mô hình phân cụm.</p></section>;
  if (!data.data) return null;
  const result = data.data.data;
  const selected = result.clusters.find((cluster) => cluster.id === focus && cluster.reports > 0);
  const current = result.current;
  const report = selected && reportLink(selected.id, { recv_from: current.start, recv_to: current.end });
  const representation = result.representation === 'tfidf' ? 'TF-IDF' : 'Biểu diễn nhị phân';
  return <div className="cluster-results" aria-busy={data.loading}>
    <CohortSummary result={result} />
    <details className="card surveillance-section cluster-disclosure">
      <summary>Cụm theo số báo cáo</summary>
      {result.clusters.length ? <ClusterList result={result} focus={focus} onSelect={setFocus} /> :
        <p className="cluster-copy">Không có báo cáo trong mẫu khớp bộ lọc.</p>}
      {selected && report && <section id="cluster-profile" aria-labelledby="cluster-profile-title"
        tabIndex={-1} ref={profile} className="cluster-profile">
        <div className="surveillance-section-head cluster-head">
          <div><h2 id="cluster-profile-title">{label(selected.number)}</h2>
            {selected.number > 0 && <p className="cluster-copy">{terms(selected)}</p>}</div>
          <Link className="btn-primary" to={report}>Mở {fmtInt(selected.reports)} báo cáo VAERS</Link>
        </div>
        <Profile cluster={selected} current={current.reports} detail={data.loading ? undefined : result.detail} />
      </section>}
    </details>
    <section className="card surveillance-section" aria-labelledby="cluster-map-title">
      <h2 id="cluster-map-title">Bản đồ UMAP của các cụm</h2>
      <SymptomClusterMap points={result.points}
        groups={result.clusters.map((cluster) => ({
          number: cluster.number, title: label(cluster.number),
          terms: cluster.number > 0 ? terms(cluster, 2) : '', reports: cluster.reports,
        }))} />
    </section>
    <details className="card surveillance-section cluster-disclosure">
      <summary>Cách đọc và giới hạn</summary>
      <p className="cluster-copy">Các cụm được tạo từ thuật ngữ đồng ghi nhận, phục vụ chọn báo cáo để rà soát. Tỷ lệ thuộc về mẫu báo cáo VAERS. Việc đánh giá nguy cơ hoặc quan hệ nhân quả cần dữ liệu bổ sung.</p>
      <p className="cluster-caption">Phương pháp {representation} → UMAP → HDBSCAN · Phiên bản {result.version}</p>
    </details>
  </div>;
}
