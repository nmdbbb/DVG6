import { useMemo, useState } from 'react';
import { apiGet, type ApiResponse } from '../../api/client';
import { fmtDeltaPct, fmtFromTo, fmtSigned, shortId } from '../../lib/adminLabels';
import { downloadCsv } from '../../lib/csv';
import { fmtDay, valueLabel } from '../../lib/exploreLabels';
import { fmtInt } from '../../lib/format';
import { chartTokens, cssVar } from '../../lib/theme';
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

/** Màu từng phần: token chart cho ba phần đầu, biến --series-4.. cho các phần sau; "chưa giải thích" luôn màu cảnh báo. */
function partColors(parts: Part[]): string[] {
  const t = chartTokens();
  const palette = [t.series1, t.series2, t.series3, ...[4, 5, 6, 7, 8].map((i) => cssVar(`--series-${i}`))];
  let next = 0;
  return parts.map((p) => {
    if (p.kind === 'unexplained') return t.critical;
    if (p.kind === 'dedup') return t.muted;
    return palette[next++ % palette.length];
  });
}

export const buildChangesOption = (parts: Part[], colors: string[]) => (t: ReturnType<typeof chartTokens>) => ({
  animation: false,
  grid: { left: 8, right: 16, top: 8, bottom: 64, containLabel: true },
  legend: { type: 'scroll', bottom: 0, icon: 'roundRect', itemWidth: 12, itemHeight: 12, textStyle: { color: t.textSecondary, fontSize: 12 } },
  tooltip: {
    trigger: 'item',
    confine: true,
    formatter: (p: { seriesName: string; value: number }) => `${p.seriesName}<br/>${fmtSigned(p.value)} báo cáo`,
  },
  xAxis: { type: 'value', name: 'Thay đổi số báo cáo (kỳ này trừ kỳ trước)', nameLocation: 'middle', nameGap: 28, nameTextStyle: { color: t.muted, fontSize: 11 }, ...axisStyle(t) },
  yAxis: { type: 'category', data: ['Thay đổi'], axisTick: { show: false }, axisLine: { lineStyle: { color: t.axis } }, axisLabel: { show: false } },
  series: parts.map((p, i) => ({
    type: 'bar',
    stack: 'delta',
    name: `${p.label} (${fmtSigned(p.delta)})`,
    data: [p.delta],
    barWidth: 40,
    itemStyle: { color: colors[i] },
  })),
});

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
  const colors = useMemo(() => (d ? partColors(d.parts) : []), [d]);
  const option = useMemo(() => (d ? buildChangesOption(d.parts, colors) : undefined), [d, colors]);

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
          <span className="swatch" style={{ background: colors[d?.parts.indexOf(p) ?? 0] }} aria-hidden="true" />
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
            <Chart option={option} height={190} ariaLabel="Biểu đồ cột chồng đóng góp của từng phần vào thay đổi số báo cáo" />
            <DataTable rows={d.parts} columns={columns} rowKey={(p) => p.key} />
          </>
        )}
      </ChartCard>
      {open && range && <ContributorsModal part={open} view={view} by={by} symptom={symptom} range={range} onClose={() => setOpen(undefined)} />}
    </>
  );
}
