import { useMemo, useState } from 'react';
import { apiGet, type ApiResponse } from '../../api/client';
import { fmtDeltaPct, fmtFromTo, fmtSigned, shortId } from '../../lib/adminLabels';
import { downloadCsv } from '../../lib/csv';
import { fmtDay, valueLabel } from '../../lib/exploreLabels';
import { fmtInt } from '../../lib/format';
import { chartTokens } from '../../lib/theme';
import { useApi } from '../../lib/useApi';
import { axisStyle, Chart } from '../Chart';
import { ChartCard } from '../ChartCard';
import { Combobox } from '../Combobox';
import { type Column, DataTable } from '../DataTable';
import { dimensionOptions } from '../explore/options';
import { Modal } from '../Modal';
import { StatusBadge } from '../QualityBadge';

type Explanation = ApiResponse<'/admin/changes'>['data'];
type Part = Explanation['parts'][number];
type View = 'drivers' | 'source';
type By = 'age_group' | 'sex';
interface Range {
  cf: string;
  ct: string;
  pf: string;
  pt: string;
}

const BY_LABEL: Record<By, string> = { age_group: 'Độ tuổi', sex: 'Giới tính' };

type Tokens = ReturnType<typeof chartTokens>;

/** Màu theo dấu: tăng / giảm khác nhau về độ sáng; 0 dùng màu trung tính. */
const signColor = (delta: number, t: Tokens) => (delta > 0 ? t.increase : delta < 0 ? t.decrease : t.muted);

/** Chữ trắng hoặc đen, tùy độ sáng của màu thanh (hex #rrggbb), để nhãn đặt trong thanh luôn đọc được. */
function inkOn(hex: string): string {
  const m = /^#([0-9a-f]{6})$/i.exec(hex);
  if (!m) return '#111111';
  const [r, g, b] = [0, 2, 4].map((i) => parseInt(m[1].slice(i, i + 2), 16) / 255);
  return 0.2126 * r + 0.7152 * g + 0.0722 * b > 0.45 ? '#111111' : '#ffffff';
}

/** Cận trục và bước chia tròn (1, 2, 5 × 10^k) bao trùm [lo, hi], chừa chỗ cho nhãn giá trị ngoài đầu thanh. */
export function niceAxis(lo: number, hi: number): { min: number; max: number; step: number } {
  const span = Math.max(hi - lo, 1);
  const raw = (span * 1.3) / 5;
  const pow = 10 ** Math.floor(Math.log10(raw));
  const step = ([1, 2, 5, 10].find((m) => m * pow >= raw) ?? 10) * pow;
  return {
    min: lo < 0 ? Math.floor((lo * 1.18) / step) * step : 0,
    max: hi > 0 ? Math.ceil((hi * 1.18) / step) * step : 0,
    step,
  };
}

const BAR_ROW = 34;
/** Số thanh + 1 dòng cách + dòng tổng. */
export const changesChartHeight = (n: number) => 96 + (n + 2) * BAR_ROW;
const TOTAL_LABEL = 'Tổng thay đổi';

/**
 * Biểu đồ thanh phân kỳ: mỗi phần một thanh (giảm sang trái, tăng sang phải), xếp theo |đóng góp| giảm dần,
 * tách bằng một dòng cách khỏi dòng cuối "Tổng thay đổi" (màu trung tính, bằng delta).
 */
export const buildChangesOption = (parts: Part[], total: number, labelOf: (p: Part) => string) => (t: Tokens) => {
  const order = [...parts].sort((a, b) => Math.abs(b.delta) - Math.abs(a.delta));
  const deltas = [...order.map((p) => p.delta), total];
  const { min, max, step } = niceAxis(Math.min(0, ...deltas), Math.max(0, ...deltas));
  const span = max - min;
  const gapIndex = order.length;
  const categories = [...order.map(labelOf), '', TOTAL_LABEL];

  const item = (value: number, color: string, bold = false) => {
    const long = Math.abs(value) / span > 0.6;
    return {
      value,
      itemStyle: { color },
      label: {
        position: long ? (value < 0 ? 'insideLeft' : 'insideRight') : value < 0 ? 'left' : 'right',
        color: long ? inkOn(color) : t.text,
        fontWeight: bold ? 700 : 400,
      },
    };
  };

  return {
    animation: false,
    grid: { left: 8, right: 24, top: 12, bottom: 44, containLabel: true },
    tooltip: {
      trigger: 'item',
      confine: true,
      backgroundColor: t.surface,
      borderColor: t.axis,
      borderWidth: 1,
      textStyle: { color: t.text, fontSize: 12 },
      extraCssText: 'opacity:1;box-shadow:0 4px 14px rgba(0,0,0,0.25);',
      // Đặt phía trên con trỏ để không che thanh đang trỏ; hết chỗ thì xuống dưới.
      position: (pt: number[], _p: unknown, _d: unknown, _r: unknown, size: { contentSize: number[]; viewSize: number[] }) => {
        const [w, h] = size.contentSize;
        const x = Math.min(Math.max(pt[0] - w / 2, 0), size.viewSize[0] - w);
        const y = pt[1] - h - 16 >= 0 ? pt[1] - h - 16 : pt[1] + 16;
        return [x, y];
      },
      formatter: (p: { dataIndex: number }) => {
        if (p.dataIndex === gapIndex) return '';
        if (p.dataIndex > gapIndex) return `${TOTAL_LABEL}<br/>${fmtSigned(total)} báo cáo (kỳ này trừ kỳ trước)`;
        const part = order[p.dataIndex];
        return `${labelOf(part)}<br/>Đóng góp: ${fmtSigned(part.delta)} báo cáo<br/>Kỳ trước → kỳ này: ${fmtFromTo(part.previous, part.current)}`;
      },
    },
    xAxis: {
      type: 'value',
      min,
      max,
      interval: step,
      name: 'Thay đổi số báo cáo (kỳ này trừ kỳ trước)',
      nameLocation: 'middle',
      nameGap: 28,
      nameTextStyle: { color: t.muted, fontSize: 11 },
      ...axisStyle(t),
    },
    yAxis: {
      type: 'category',
      inverse: true,
      data: categories,
      axisTick: { show: false },
      axisLine: { onZero: false, lineStyle: { color: t.axis } },
      axisLabel: { color: t.textSecondary, fontSize: 12, interval: 0 },
    },
    series: [
      {
        type: 'bar',
        barMaxWidth: 22,
        data: [...order.map((p) => item(p.delta, signColor(p.delta, t))), { value: null }, item(total, t.muted, true)],
        label: { show: true, formatter: (p: { value: number | null }) => (p.value == null ? '' : fmtSigned(p.value)), fontSize: 12 },
        markLine: {
          silent: true,
          symbol: 'none',
          label: { show: false },
          data: [
            { xAxis: 0, lineStyle: { color: t.axis, type: 'solid' } },
            { yAxis: gapIndex, lineStyle: { color: t.grid, type: 'solid' } },
          ],
        },
      },
    ],
  };
};

interface ContributorsProps {
  part: Part;
  view: View;
  by: By;
  symptom: string | undefined;
  range: Range;
  onClose: () => void;
}

const PAGE = 25;

function ContributorsModal({ part, view, by, symptom, range, onClose }: ContributorsProps) {
  const [offset, setOffset] = useState(0);
  const res = useApi(
    () =>
      apiGet('/admin/changes/contributors', {
        query: { from: range.cf, to: range.ct, prev_from: range.pf, prev_to: range.pt, view, by, symptom, part: part.key, limit: PAGE, offset },
      }),
    `admin:contrib:${JSON.stringify([part.key, view, by, symptom, range, offset])}`,
  );
  const d = res.data?.data;
  type Item = NonNullable<typeof d>['items'][number];
  const columns: Column<Item>[] = [
    { key: 'k', header: 'Mã báo cáo (VAERS_ID)', render: (r) => r.report_key },
    { key: 'd', header: 'Ngày nhận (recvdate)', render: (r) => fmtDay(r.recvdate) },
    { key: 'p', header: 'Kỳ', render: (r) => (r.period === 'current' ? 'Kỳ này' : 'Kỳ trước') },
    {
      key: 't',
      header: 'Loại',
      render: (r) => (r.kind === 'report' ? 'Báo cáo giữ lại' : `Trùng, đã loại (giữ ${r.kept_report_key})`),
    },
    { key: 'b', header: 'Lô nạp', render: (r) => <code>{shortId(r.batch_id)}</code> },
  ];
  return (
    <Modal title={`Báo cáo đóng góp: ${part.label}`} onClose={onClose}>
      {res.error && (
        <p className="error" role="alert">
          Không tải được danh sách: {res.error}
        </p>
      )}
      {res.loading && !d && <div className="skeleton" aria-label="Đang tải" />}
      {d && (
        <>
          <p className="muted">
            {fmtInt(d.total)} báo cáo thuộc phần này trong hai kỳ. Danh sách chỉ nêu mã báo cáo và lô; không nêu nội dung báo cáo.
          </p>
          <DataTable rows={d.items} columns={columns} rowKey={(r) => `${r.kind}:${r.report_key}`} empty="Phần này không có danh sách báo cáo." />
          <div className="pager">
            <button type="button" className="btn-ghost" onClick={() => downloadCsv(`dong_gop_${part.key.slice(0, 12)}.csv`, d.items)} disabled={!d.items.length}>
              Tải CSV trang này
            </button>
            <button type="button" className="btn-ghost" disabled={offset === 0} onClick={() => setOffset(Math.max(0, offset - PAGE))}>
              ‹ Trước
            </button>
            <span>
              {d.total === 0 ? 0 : offset + 1}–{Math.min(offset + PAGE, d.total)} / {fmtInt(d.total)}
            </span>
            <button type="button" className="btn-ghost" disabled={offset + PAGE >= d.total} onClick={() => setOffset(offset + PAGE)}>
              Sau ›
            </button>
          </div>
        </>
      )}
    </Modal>
  );
}

export function ChangesCard() {
  const period = useApi(() => apiGet('/explore/period'), 'admin:period');
  const per = period.data?.data;
  const [view, setView] = useState<View>('drivers');
  const [by, setBy] = useState<By>('age_group');
  const [symptom, setSymptom] = useState<string>();
  const [override, setOverride] = useState<Partial<Range>>({});
  const [open, setOpen] = useState<Part>();

  const range: Range | undefined = per?.current.start && per.current.end && per.previous.start && per.previous.end
    ? {
        cf: override.cf ?? per.current.start,
        ct: override.ct ?? per.current.end,
        pf: override.pf ?? per.previous.start,
        pt: override.pt ?? per.previous.end,
      }
    : undefined;
  const invalid = range && (range.cf > range.ct || range.pf > range.pt);
  const callable = range && !invalid;

  const res = useApi(
    () =>
      callable
        ? apiGet('/admin/changes', { query: { from: range.cf, to: range.ct, prev_from: range.pf, prev_to: range.pt, view, by, symptom } })
        : (Promise.resolve(undefined) as never),
    `admin:changes:${JSON.stringify([range, view, by, symptom, !!callable])}`,
  );
  const d = res.data?.data;
  const option = useMemo(
    () => (d ? buildChangesOption(d.parts, d.delta, (p) => (p.kind === 'group' ? valueLabel(by, p.key) : p.label)) : undefined),
    [d, by],
  );

  const dateInput = (key: keyof Range, label: string) => (
    <label>
      {label}
      <input
        type="date"
        value={range?.[key] ?? ''}
        min={per?.data_min ?? undefined}
        max={per?.data_max ?? undefined}
        onChange={(e) => setOverride((o) => ({ ...o, [key]: e.target.value || undefined }))}
      />
    </label>
  );

  const controls = (
    <>
      <div className="seg" role="group" aria-label="Cách giải thích">
        <button type="button" aria-pressed={view === 'drivers'} className={view === 'drivers' ? 'on' : undefined} onClick={() => setView('drivers')}>
          Yếu tố đóng góp
        </button>
        <button type="button" aria-pressed={view === 'source'} className={view === 'source' ? 'on' : undefined} onClick={() => setView('source')}>
          Theo nguồn dữ liệu
        </button>
      </div>
      {view === 'drivers' && (
        <div className="seg" role="group" aria-label="Nhóm giải thích">
          {(['age_group', 'sex'] as const).map((v) => (
            <button key={v} type="button" aria-pressed={by === v} className={by === v ? 'on' : undefined} onClick={() => setBy(v)}>
              {BY_LABEL[v]}
            </button>
          ))}
        </div>
      )}
      <div className="admin-periods">
        {dateInput('cf', 'Kỳ này từ')}
        {dateInput('ct', 'đến')}
        {dateInput('pf', 'Kỳ so sánh từ')}
        {dateInput('pt', 'đến')}
        <button type="button" className="btn-ghost" onClick={() => setOverride({})} disabled={Object.keys(override).length === 0}>
          Về kỳ mặc định
        </button>
      </div>
      <label>
        Triệu chứng (tùy chọn)
        <Combobox label="Triệu chứng" value={symptom} placeholder="Mọi triệu chứng" fetchOptions={dimensionOptions('symptom')} onChange={setSymptom} />
      </label>
    </>
  );

  const columns: Column<Part>[] = [
    {
      key: 'label',
      header: view === 'drivers' ? BY_LABEL[by] : 'Phần',
      render: (p) => (
        <span className="swatch-label">
          <span
            style={{ color: p.delta > 0 ? 'var(--delta-up)' : p.delta < 0 ? 'var(--delta-down)' : 'var(--text-muted)', fontWeight: 700 }}
            role="img"
            aria-label={p.delta > 0 ? 'tăng' : p.delta < 0 ? 'giảm' : 'không đổi'}
          >
            {p.delta > 0 ? '▲' : p.delta < 0 ? '▼' : '–'}
          </span>
          {p.kind === 'group' ? valueLabel(by, p.key) : p.label}
          {p.batch_status && p.batch_status !== 'success' && <StatusBadge tone="warning">{p.batch_status}</StatusBadge>}
        </span>
      ),
      sortValue: (p) => p.label,
    },
    { key: 'ft', header: 'Kỳ trước → kỳ này', numeric: true, render: (p) => fmtFromTo(p.previous, p.current) },
    { key: 'delta', header: 'Đóng góp', numeric: true, render: (p) => fmtSigned(p.delta), sortValue: (p) => p.delta },
    {
      key: 'who',
      header: '',
      render: (p) =>
        p.kind === 'unexplained' ? null : (
          <button type="button" className="btn-ghost" onClick={() => setOpen(p)}>
            Xem báo cáo
          </button>
        ),
    },
  ];

  return (
    <>
      <ChartCard
        title="Vì sao số liệu thay đổi?"
        subtitle={
          d
            ? `Số báo cáo khác nhau nhận (recvdate) ${fmtDay(d.current.start)}–${fmtDay(d.current.end)}: ${fmtInt(d.current.n)}; kỳ so sánh ${fmtDay(d.previous.start)}–${fmtDay(d.previous.end)}: ${fmtInt(d.previous.n)}. Thay đổi ${fmtSigned(d.delta)} báo cáo (${fmtDeltaPct(d.delta_pct)}). Các phần cộng lại bằng thay đổi này.`
            : 'Chênh lệch số báo cáo giữa hai kỳ theo ngày VAERS nhận (recvdate), tách thành các phần cộng lại đúng bằng chênh lệch.'
        }
        n={d ? `${fmtInt(d.current.n)} và ${fmtInt(d.previous.n)} báo cáo` : undefined}
        meta={res.data?.meta}
        rows={d?.parts}
        csvName="van_hanh_giai_thich_thay_doi.csv"
        state={{ loading: (res.loading && !res.data) || (period.loading && !per), error: res.error ?? period.error }}
        controls={controls}
        warnings={[
          invalid && 'Đầu mút bắt đầu của mỗi kỳ phải nhỏ hơn hoặc bằng đầu mút kết thúc.',
          d && !d.complete && `Giải thích chưa đầy đủ: ${d.incomplete_reasons.join(' ')}`,
        ]}
        notes={[
          d?.scope_note,
          'Màu thanh theo dấu: ▲ xanh đậm là tăng, ▼ cam là giảm so với kỳ trước. Thanh “Tổng thay đổi” (xám) bằng tổng các phần.',
          view === 'drivers' && 'Độ tuổi và giới tính loại trừ nhau trong một báo cáo nên các phần cộng đúng bằng thay đổi. Hãng vắc xin không dùng ở đây vì một báo cáo có thể ghi nhiều hãng.',
          view === 'source' && 'Mỗi lô là chênh lệch số báo cáo hợp lệ nhận được trước khi khử trùng lặp; phần “Loại do trùng lặp” trừ đi số báo cáo trùng đã bị loại. Dữ liệu VAERS hiện chỉ đến từ một lô nạp nên thường chỉ có một thanh lô.',
          d?.complete && 'Đã đối soát đủ: không còn phần “chưa giải thích”.',
        ]}
      >
        {!d || !option ? (
          invalid ? null : <div className="skeleton" aria-label="Đang tải" />
        ) : d.current.n === 0 && d.previous.n === 0 ? (
          <p className="muted card-empty">Không có báo cáo nào trong hai kỳ và bộ lọc đã chọn.</p>
        ) : (
          <>
            {d.complete ? (
              <StatusBadge tone="good">Giải thích đầy đủ</StatusBadge>
            ) : (
              <StatusBadge tone="warning">Giải thích chưa đầy đủ</StatusBadge>
            )}
            <Chart
              option={option}
              height={changesChartHeight(d.parts.length)}
              ariaLabel={`Biểu đồ thanh phân kỳ: đóng góp của từng phần vào thay đổi ${fmtSigned(d.delta)} báo cáo giữa hai kỳ`}
            />
            <DataTable rows={d.parts} columns={columns} rowKey={(p) => p.key} />
          </>
        )}
      </ChartCard>
      {open && range && <ContributorsModal part={open} view={view} by={by} symptom={symptom} range={range} onClose={() => setOpen(undefined)} />}
    </>
  );
}
