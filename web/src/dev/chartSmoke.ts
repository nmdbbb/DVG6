// Smoke test cho option ECharts của trang Khám phá. Chạy bằng `npm run smoke:charts` (cũng nằm trong `npm run build`).
//
// Dựng option của TỪNG card từ dữ liệu mẫu có đúng kiểu của API (đổi schema thì tsc báo lỗi ở đây), rồi cho
// ECharts vẽ ở chế độ server-side (không cần DOM). Lỗi cấu hình như "Heatmap must use with visualMap"
// ném ngay lúc vẽ, nên bắt được ở build chứ không chỉ khi mở trình duyệt.
import * as echarts from 'echarts';
import type { ApiResponse } from '../api/client';
import { buildChangesOption, niceAxis } from '../components/admin/ChangesCard';
import { withBase } from '../components/Chart';
import { buildCooccurrence } from '../components/explore/CooccurrenceCard';
import { buildFrequencyOption } from '../components/explore/FrequencyCard';
import { buildGroup } from '../components/explore/GroupCard';
import { binHistogram, buildBoxOption, buildHistOption } from '../components/explore/OnsetCard';
import { buildOutcomes } from '../components/explore/OutcomesCard';
import { buildTrendOption } from '../components/explore/TrendCard';
import type { chartTokens } from '../lib/theme';

type Tokens = ReturnType<typeof chartTokens>;
type OptionFn = (t: Tokens) => echarts.EChartsCoreOption;

const tokens: Tokens = {
  series1: '#2a78d6',
  series2: '#eb6834',
  series3: '#5b3fa0',
  good: '#0ca30c',
  warning: '#fab219',
  critical: '#d03b3b',
  text: '#0b0b0b',
  textSecondary: '#52514e',
  muted: '#898781',
  grid: '#e1e0d9',
  axis: '#c3c2b7',
  surface: '#fcfcfb',
  increase: '#1f5fb0',
  decrease: '#f0a15a',
};

type AdminPart = ApiResponse<'/admin/changes'>['data']['parts'][number];
const adminPart = (key: string, delta: number): AdminPart => ({
  key,
  kind: 'group',
  label: key,
  delta,
  current: Math.max(delta, 0),
  previous: Math.max(-delta, 0),
});

// ---- dữ liệu mẫu (đúng kiểu API) ----
const month = (i: number) => `2021-${String(i).padStart(2, '0')}-01`;
const trend: ApiResponse<'/explore/trend'>['data']['series'] = [
  ...[7, 8, 9, 10, 11, 12].map((m, i) => ({
    period: 'current' as const,
    recv_month: month(m),
    month_index: i,
    n_reports: 30000 + i * 1000,
    is_partial: m === 12,
  })),
  ...[1, 2, 3, 4, 5, 6].map((m, i) => ({
    period: 'previous' as const,
    recv_month: month(m),
    month_index: i,
    n_reports: 50000 - i * 1000,
    is_partial: false,
  })),
];

const makers = ['PFIZER-BIONTECH', 'MODERNA', 'JANSSEN'];
const frequency: ApiResponse<'/explore/symptom-frequency'>['data'] = ['Headache', 'Fatigue', 'Chills'].flatMap((s, i) =>
  makers.map((m, j) => ({ symptom: s, manufacturer: m, n_reports: 1000 * (i + 1) + j, denominator: 50000, pct: 2 * (i + 1) + j })),
);

const onsetStat = (symptom: string, n: number) => ({
  symptom,
  report_count: n,
  min_days: 0,
  q1_days: 0,
  median_days: 1,
  q3_days: 2.5,
  max_days: 40,
  lower_whisker: 0,
  upper_whisker: 6,
  reports_0_1_day: n / 2,
  reports_2_7_days: n / 4,
  reports_8_30_days: n / 8,
  reports_over_30_days: n / 8,
});
const onsetTop = [onsetStat('Headache', 8000), onsetStat('Fatigue', 6000), onsetStat('Pyrexia', 5000)];
const onsetHist = [0, 1, 2, 3, 5, 31, 100, 327].map((day) => ({ day, n_reports: 1000 - day }));  // có ngày trống và ngày > 30

const outcomeNames = ['hospitalized', 'er_visit', 'life_threatening', 'disability', 'death'] as const;
const outcomes: ApiResponse<'/explore/outcomes'>['data'] = ['Headache', 'Fatigue'].flatMap((s, i) =>
  outcomeNames.map((o, j) => ({ symptom: s, symptom_rank: i + 1, outcome: o, n_reports: 10 * (j + 1), denominator: 1000, pct: j + 1 })),
);

const groupRows = (xs: string[], ys: string[]): ApiResponse<'/explore/by-group'>['data'] =>
  ['Headache', 'Fatigue'].flatMap((s) =>
    xs.flatMap((gx, i) => ys.map((gy, j) => ({ group_x: gx, group_y: gy, symptom: s, group_reports: 500 + i * 10 + j, symptom_reports: 50 + i + j, pct: 10 + i + j }))),
  );
const ageSex = groupRows(['5-11', '12-15', '66+', 'UNKNOWN'], ['F', 'M', 'UNKNOWN / UNSPECIFIED']);
const productDose = groupRows(['Vaccine A', 'Vaccine B', 'UNKNOWN'], ['1', '2', 'UNKNOWN']);

const cooc = (metric: 'count' | 'lift'): ApiResponse<'/explore/cooccurrence'>['data'] => {
  const names = ['Headache', 'Fatigue', 'Pyrexia'];
  return {
    metric,
    total_reports: 100000,
    symptoms: names.map((symptom, i) => ({ symptom, rank: i + 1, n_reports: 20000 - i * 3000 })),
    cells: names.flatMap((x, i) =>
      names.map((y, j) => {
        const diag = i === j;
        const co = diag ? 20000 - i * 3000 : 4000 - Math.abs(i - j) * 500;
        const lift = diag ? null : 1.5 + i * 0.1 + j * 0.05;
        return {
          x,
          y,
          co_reports: co,
          value: metric === 'count' ? co : lift,
          support: co / 100000,
          p_y_given_x: diag ? 1 : 0.2,
          lift,
        };
      }),
    ),
  };
};

// ---- danh sách option cần vẽ (cả dữ liệu thường lẫn dữ liệu rỗng, vì useMemo chạy cả khi chưa có dữ liệu) ----
const cases: [string, OptionFn][] = [
  ['trend', buildTrendOption(trend)],
  ['trend (rỗng)', buildTrendOption([])],
  ['A1 tần suất theo hãng', buildFrequencyOption(frequency)],
  ['A1 (rỗng)', buildFrequencyOption([])],
  ['A9 box plot', buildBoxOption(onsetTop)],
  ['A9 box plot (rỗng)', buildBoxOption([])],
  ['A9 histogram', buildHistOption(binHistogram(onsetHist))],
  ['A9 histogram (null)', buildHistOption(null)],
  ['A10 kết cục', buildOutcomes(outcomes).option],
  ['A10 (rỗng)', buildOutcomes([]).option],
  ['A12 tuổi x giới', buildGroup(ageSex, 'Headache', 'age_group', 'sex').option],
  ['A12 sản phẩm x mũi', buildGroup(productDose, 'Fatigue', 'product', 'dose_series').option],
  ['A12 (rỗng)', buildGroup([], undefined, 'age_group', 'sex').option],
  ['A11 số cặp (có đường chéo xám)', buildCooccurrence(cooc('count'), 'count').option],
  ['A11 lift (đường chéo null)', buildCooccurrence(cooc('lift'), 'lift').option],
  ['A11 (rỗng)', buildCooccurrence(undefined, 'count').option],
  ['admin: yếu tố đóng góp (âm và dương)', buildChangesOption([adminPart('18-29', -135940), adminPart('30-49', 47282), adminPart('UNKNOWN', -16745)], -105403, (p) => p.label)],
  ['admin: chỉ âm', buildChangesOption([adminPart('A', -500)], -500, (p) => p.label)],
  ['admin: toàn 0', buildChangesOption([adminPart('A', 0)], 0, (p) => p.label)],
];

// niceAxis: cận và bước tròn, bao trùm dữ liệu
for (const [lo, hi] of [[-135940, 47282], [-3, 0], [0, 7], [0, 0]] as const) {
  const a = niceAxis(lo, hi);
  const k = Math.log10(a.step);
  const mant = a.step / 10 ** Math.floor(k);
  if (a.min > lo || a.max < hi || ![1, 2, 5, 10].includes(Math.round(mant)) || a.min % a.step !== 0 || a.max % a.step !== 0) {
    console.error(`  FAIL niceAxis(${lo}, ${hi}) = ${JSON.stringify(a)}`);
    process.exit(1);
  }
}
console.log('  ok   niceAxis (cận tròn, bao trùm dữ liệu)');

// binHistogram: 0..30 từng ngày + một cột gộp, tổng không đổi
const binned = binHistogram(onsetHist);
const sum = (xs: number[]) => xs.reduce((a, b) => a + b, 0);
if (binned.length !== 32 || sum(binned.map((b) => b.n)) !== sum(onsetHist.map((b) => b.n_reports)) || binned[31].n !== 969 + 900 + 673) {
  console.error('  FAIL binHistogram: tổng/ cột gộp không đúng');
  process.exit(1);
}
console.log('  ok   binHistogram (31 cột ngày + 1 cột gộp, tổng giữ nguyên)');

let failed = 0;
for (const [name, option] of cases) {
  const chart = echarts.init(null as unknown as HTMLElement, undefined, { renderer: 'svg', ssr: true, width: 900, height: 500 });
  try {
    chart.setOption(withBase(tokens, option), true);
    const svg = chart.renderToSVGString();
    if (!svg.includes('<svg')) throw new Error('không ra SVG');
    console.log(`  ok   ${name}`);
  } catch (e) {
    failed++;
    console.error(`  FAIL ${name}: ${e instanceof Error ? e.message : e}`);
  } finally {
    chart.dispose();
  }
}
if (failed) {
  console.error(`\n${failed}/${cases.length} option ECharts không vẽ được.`);
  process.exit(1);
}
console.log(`\nSmoke biểu đồ: ${cases.length}/${cases.length} option vẽ được.`);
