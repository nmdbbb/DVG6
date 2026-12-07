import { useMemo } from 'react';
import { apiGet, type ApiResponse } from '../../api/client';
import { Chart } from '../Chart';
import { ChartCard } from '../ChartCard';
import { Combobox } from '../Combobox';
import { fmtInt } from '../../lib/format';
import { A12_DEFAULT, TOP_N } from '../../lib/exploreFilters';
import { DIM_LABEL, fmtPctPts, valueLabel } from '../../lib/exploreLabels';
import type { chartTokens } from '../../lib/theme';
import { type HeatCell, heatmapOption } from './heatmap';
import { dimensionOptions } from './options';
import { EMPTY, toCardState, useExplore, useExploreApi } from './context';

const DIMS = ['product', 'manufacturer', 'dose_series', 'age_group', 'sex', 'report_year'] as const;
type Dim = (typeof DIMS)[number];
const AGE_ORDER = ['5-11', '12-15', '16-18', '19-30', '31-50', '51-65', '66+'];
const MAX_GROUPS = 10;

const isUnknown = (v: string) => v.toUpperCase().startsWith('UNKNOWN');
const asDim = (v: string | null, fallback: Dim): Dim => ((DIMS as readonly string[]).includes(v ?? '') ? (v as Dim) : fallback);

/** Thứ tự nhóm theo chiều: tuổi/mũi/năm theo thứ tự tự nhiên, còn lại theo số báo cáo; UNKNOWN luôn cuối. */
function orderGroups(dim: Dim, sizes: Map<string, number>): string[] {
  const all = [...sizes.keys()];
  const known = all
    .filter((v) => !isUnknown(v))
    .sort((a, b) => sizes.get(b)! - sizes.get(a)! || a.localeCompare(b))
    .slice(0, MAX_GROUPS);
  const natural = (a: string, b: string) => Number(a) - Number(b);
  if (dim === 'age_group') known.sort((a, b) => (AGE_ORDER.indexOf(a) + 1 || 99) - (AGE_ORDER.indexOf(b) + 1 || 99));
  else if (dim === 'sex') known.sort((a, b) => (a === 'F' ? -1 : b === 'F' ? 1 : a.localeCompare(b)));
  else if (dim === 'dose_series' || dim === 'report_year') known.sort(natural);
  return [...known, ...all.filter(isUnknown)];
}

type GroupRows = ApiResponse<'/explore/by-group'>['data'];

export function GroupCard() {
  const ctx = useExplore();
  const { applied, params, setParam } = ctx;
  const x = asDim(params.get('a12x'), A12_DEFAULT.x);
  let y = asDim(params.get('a12y'), A12_DEFAULT.y);
  if (y === x) y = DIMS.find((d) => d !== x)!;
  const symptom = params.get('a12s') || applied.symptom || undefined;

  const res = useExploreApi(
    (q) => apiGet('/explore/by-group', { query: { ...q, x, y, top_n: TOP_N, symptom } }),
    `a12:${x}:${y}:${symptom ?? ''}`,
  );
  const rows = res.data?.data ?? EMPTY;

  const symptoms = useMemo(() => {
    const tot = new Map<string, number>();
    rows.forEach((r) => tot.set(r.symptom, (tot.get(r.symptom) ?? 0) + r.symptom_reports));
    return [...tot.keys()].sort((a, b) => tot.get(b)! - tot.get(a)!);
  }, [rows]);
  const shown = symptoms[0]; // mặc định: triệu chứng đứng đầu; khi đã chọn triệu chứng thì API chỉ trả đúng triệu chứng đó

  const { option, nGroups, hidden, width, height } = useMemo(() => buildGroup(rows, shown, x, y), [rows, shown, x, y]);

  const swapAware = (axis: 'a12x' | 'a12y', v: string) => {
    const other = axis === 'a12x' ? y : x;
    setParam(axis, v);
    if (v === other) setParam(axis === 'a12x' ? 'a12y' : 'a12x', axis === 'a12x' ? x : y); // đổi chỗ để hai trục luôn khác nhau
  };

  const state = toCardState(res, ctx, !!res.data && rows.length === 0);
  const select = (axis: 'a12x' | 'a12y', val: Dim, label: string) => (
    <label>
      <span>{label}</span>
      <select value={val} onChange={(e) => swapAware(axis, e.target.value)}>
        {DIMS.map((d) => (
          <option key={d} value={d}>
            {DIM_LABEL[d]}
          </option>
        ))}
      </select>
    </label>
  );

  return (
    <ChartCard
      title="% báo cáo có triệu chứng theo nhóm"
      subtitle={`Mỗi ô: % báo cáo của nhóm (${DIM_LABEL[x]} × ${DIM_LABEL[y]}) có triệu chứng; rê chuột để xem số báo cáo có triệu chứng / số báo cáo của nhóm. Mẫu số = số báo cáo khác nhau của nhóm trong kỳ và bộ lọc; một báo cáo ghi nhiều vắc xin có thể thuộc nhiều nhóm sản phẩm, hãng hoặc mũi.`}
      n={rows.length ? `${fmtInt(nGroups)} nhóm hiển thị; n của từng nhóm trong tooltip` : undefined}
      meta={res.data?.meta}
      rows={rows}
      csvName="khampha_triechung_theo_nhom.csv"
      state={state}
      controls={
        <>
          {select('a12x', x, 'Trục ngang')}
          {select('a12y', y, 'Trục dọc')}
          <label>
            <span>Triệu chứng</span>
            {/* Một ô duy nhất: mặc định là triệu chứng đứng đầu; gõ để tìm bất kỳ triệu chứng nào (/dimensions/symptom). */}
            <Combobox
              label="Triệu chứng của bản đồ nhiệt nhóm"
              value={symptom ?? shown}
              clearable={!!symptom}
              placeholder="Tìm triệu chứng…"
              fetchOptions={dimensionOptions('symptom')}
              onChange={(v) => setParam('a12s', v)}
            />
          </label>
        </>
      }
      warnings={[
        hidden > 0 && `Chưa hiển thị đủ: chỉ ${MAX_GROUPS} nhóm lớn nhất mỗi trục (cộng nhóm UNKNOWN); ${fmtInt(hidden)} nhóm nhỏ hơn chỉ có trong CSV.`,
      ]}
      notes={['Màu đậm hơn = % cao hơn trong cùng bản đồ.']}
    >
      <Chart option={option} height={height} minWidth={width} ariaLabel="Bản đồ nhiệt: tỷ lệ báo cáo có triệu chứng theo hai chiều nhóm" />
    </ChartCard>
  );
}

/** Dựng option/mô hình biểu đồ (hàm thuần, không đụng DOM) để dùng lại trong smoke test. */
export function buildGroup(rows: GroupRows, shown: string | undefined, x: Dim, y: Dim) {
    const mine = rows.filter((r) => r.symptom === shown);
    const xSizes = new Map<string, number>();
    const ySizes = new Map<string, number>();
    mine.forEach((r) => {
      xSizes.set(r.group_x, Math.max(xSizes.get(r.group_x) ?? 0, r.group_reports));
      ySizes.set(r.group_y, Math.max(ySizes.get(r.group_y) ?? 0, r.group_reports));
    });
    const xv = orderGroups(x, xSizes);
    const yv = orderGroups(y, ySizes);
    const cells: HeatCell[] = [];
    let max = 0;
    for (const r of mine) {
      const xi = xv.indexOf(r.group_x);
      const yi = yv.indexOf(r.group_y);
      if (xi < 0 || yi < 0) continue;
      max = Math.max(max, r.pct ?? 0);
      cells.push({
        x: xi,
        y: yi,
        value: r.pct,
        text: fmtPctPts(r.pct), // chỉ %; số báo cáo/mẫu số nằm trong tooltip để ô không bị chữ chồng nhau
        tip: `${r.symptom}\n${DIM_LABEL[x]}: ${valueLabel(x, r.group_x)} · ${DIM_LABEL[y]}: ${valueLabel(y, r.group_y)}\n${fmtPctPts(r.pct, 2)} — ${fmtInt(r.symptom_reports)} trên ${fmtInt(r.group_reports)} báo cáo của nhóm`,
      });
    }
    return {
      width: Math.max(560, xv.length * 104 + 190), // ~104 px mỗi cột + chỗ cho nhãn trục dọc
      height: Math.max(300, yv.length * 46 + 110), // chỗ cho nhãn trục ngang nhiều dòng
      nGroups: xv.length * yv.length,
      hidden: Math.max(0, xSizes.size - xv.length) + Math.max(0, ySizes.size - yv.length),
      option: (t: ReturnType<typeof chartTokens>) =>
        heatmapOption(t, {
          xs: xv.map((v) => valueLabel(x, v)),
          ys: yv.map((v) => valueLabel(y, v)),
          cells,
          max,
          xWrap: 14,
          labelSize: 11,
        }),
    };
}
