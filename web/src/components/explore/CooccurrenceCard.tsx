import { Link } from 'react-router-dom';
import { useMemo } from 'react';
import { apiGet, type ApiResponse } from '../../api/client';
import { Chart } from '../Chart';
import { ChartCard } from '../ChartCard';
import { fmtInt } from '../../lib/format';
import { symptomLabel } from '../../lib/symptom_vi';
import { fmtPctPts } from '../../lib/exploreLabels';
import { TOP_N } from '../../lib/exploreFilters';
import type { chartTokens } from '../../lib/theme';
import { type HeatCell, heatmapOption } from './heatmap';
import { type PageQuery, toCardState, useExplore, useExploreApi } from './context';

type CoocData = ApiResponse<'/explore/cooccurrence'>['data'];
type Metric = 'count' | 'lift';
const fmtLift = (v: number | null) => (v == null ? '' : v.toFixed(2).replace('.', ','));

export function CooccurrenceCard({ surveillance = false }: { surveillance?: boolean }) {
  const ctx = useExplore();
  const { applied, params, setParam } = ctx;
  const metric: Metric = params.get('a11m') === 'lift' ? 'lift' : 'count';
  const res = useExploreApi(
    (q) => apiGet('/explore/cooccurrence', { query: { ...q, top_n: TOP_N, metric } }),
    `a11:${metric}`,
  );
  const d = res.data?.data;

  const { option, names } = useMemo(() => buildCooccurrence(d, metric), [d, metric]);

  const state = toCardState(res, ctx, !!d && d.cells.length === 0);
  const toggle = (
    <div className="seg" role="group" aria-label="Chỉ số hiển thị">
      {(['count', 'lift'] as const).map((m) => (
        <button
          key={m}
          type="button"
          aria-pressed={metric === m}
          className={metric === m ? 'on' : undefined}
          onClick={() => setParam('a11m', m === 'count' ? undefined : m)}
        >
          {m === 'count' ? 'Số cặp' : 'Lift'}
        </button>
      ))}
    </div>
  );

  return (
    <ChartCard
      title="Triệu chứng cùng xuất hiện trong một báo cáo"
      subtitle={
        d
          ? `${metric === 'count' ? 'Số báo cáo có cả hai triệu chứng' : 'Lift = support(A và B) / (support(A) × support(B))'}. Mẫu số của support và lift = ${fmtInt(d.total_reports)} báo cáo trong kỳ và bộ lọc.`
          : 'Số báo cáo có cả hai triệu chứng.'
      }
      n={d ? `${fmtInt(d.total_reports)} báo cáo; ${fmtInt(names.length)} triệu chứng hàng đầu` : undefined}
      meta={res.data?.meta}
      rows={d?.cells}
      csvName={`khampha_dongxuathien_${metric}.csv`}
      state={state}
      controls={toggle}
      notes={[
        metric === 'lift'
          ? 'Lift lớn hơn 1: hai triệu chứng cùng được nêu trong một báo cáo nhiều hơn kỳ vọng nếu độc lập. Ô xám (đường chéo) là tổng số báo cáo có triệu chứng đó, không tham gia thang màu. Đồng xuất hiện không phải quan hệ nhân quả.'
          : 'Ô xám (đường chéo) là tổng số báo cáo có triệu chứng đó, không tham gia thang màu. Đồng xuất hiện trong báo cáo không phải quan hệ nhân quả.',
        applied.symptom && `Chỉ giữ các ô có triệu chứng “${applied.symptom}” ở hàng hoặc cột.`,
      ]}
    >
      <Chart option={option} height={Math.max(320, names.length * 38 + 120)} minWidth={Math.max(560, names.length * 84 + 200)} ariaLabel="Bản đồ nhiệt các cặp triệu chứng cùng xuất hiện trong báo cáo" />
      {surveillance && d && ctx.q && <PairDetail data={d} q={ctx.q} />}
    </ChartCard>
  );
}

function PairDetail({ data, q }: { data: CoocData; q: PageQuery }) {
  const pairs = data.cells.filter((cell) => cell.x !== cell.y &&
      (q.symptom ? cell.x === q.symptom : cell.x < cell.y))
    .sort((a, b) => b.co_reports - a.co_reports).slice(0, 12);
  const denom = new Map(data.symptoms.map((term) => [term.symptom, term.n_reports]));
  if (pairs.length === 0) return null;
  return <details className="eda-details">
    <summary>Mở báo cáo theo cặp triệu chứng</summary>
    <div className="eda-table"><table>
      <thead><tr><th scope="col">Cặp triệu chứng</th><th scope="col">Trên toàn nhóm</th>
        <th scope="col">Trong báo cáo có triệu chứng đứng trước</th></tr></thead>
      <tbody>{pairs.map((row) => {
        const search = new URLSearchParams({
          view: 'reports', report_origin: 'analysis', eda: 'A11', symptom: row.x, co_symptom: row.y,
        });
        for (const [key, value] of Object.entries(q)) if (key !== 'symptom' && value) search.set(key, value);
        return <tr key={JSON.stringify([row.x, row.y])}>
          <th scope="row">{symptomLabel(row.x)} × {symptomLabel(row.y)}</th>
          <td><Link to={{ pathname: '/doctor', search: search.toString() }}>{fmtInt(row.co_reports)} / {fmtInt(data.total_reports)}</Link></td>
          <td>{fmtInt(row.co_reports)} / {fmtInt(denom.get(row.x))} · {fmtPctPts(row.p_y_given_x == null ? null : row.p_y_given_x * 100)}</td>
        </tr>;
      })}</tbody>
    </table></div>
  </details>;
}

/** Dựng option/mô hình biểu đồ (hàm thuần, không đụng DOM) để dùng lại trong smoke test. */
export function buildCooccurrence(d: CoocData | undefined, metric: Metric) {
    const names = (d?.symptoms ?? []).map((s) => s.symptom);
    const cells: HeatCell[] = [];
    let max = 0;
    for (const c of d?.cells ?? []) {
      const x = names.indexOf(c.x);
      const y = names.indexOf(c.y);
      if (x < 0 || y < 0) continue;
      const diagonal = c.x === c.y;
      // Thang màu chỉ tính từ ô ngoài đường chéo; đường chéo (tổng của chính triệu chứng) hiện xám, vẫn giữ số.
      if (!diagonal && c.value != null) max = Math.max(max, c.value);
      cells.push({
        x,
        y,
        value: c.value,
        neutral: diagonal,
        text: diagonal ? fmtInt(c.co_reports) : metric === 'count' ? fmtInt(c.co_reports) : fmtLift(c.value),
        tip: diagonal
          ? `${c.x}\n${fmtInt(c.co_reports)} báo cáo có triệu chứng này`
          : `${c.y} & ${c.x}\n${fmtInt(c.co_reports)} báo cáo có cả hai (${fmtPctPts(c.support * 100, 2)} trong ${fmtInt(d?.total_reports)} báo cáo)\nP(${c.y} | ${c.x}) = ${fmtPctPts(c.p_y_given_x == null ? null : c.p_y_given_x * 100, 1)}\nLift = ${fmtLift(c.lift)}`,
      });
    }
    return {
      names,
      option: (t: ReturnType<typeof chartTokens>) =>
        heatmapOption(t, { xs: names, ys: names, cells, max, xWrap: 14, labelSize: 11 }),
    };
}
