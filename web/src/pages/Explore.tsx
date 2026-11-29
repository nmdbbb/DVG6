import { useMemo } from 'react';
import { apiGet } from '../api/client';
import { ErrorBoundary } from '../components/ErrorBoundary';
import { FilterBar, type AnyFilterDef } from '../components/FilterBar';
import { CooccurrenceCard } from '../components/explore/CooccurrenceCard';
import { ExploreContext, type ExploreCtx, type PageQuery } from '../components/explore/context';
import { FrequencyCard } from '../components/explore/FrequencyCard';
import { GroupCard } from '../components/explore/GroupCard';
import { OnsetCard } from '../components/explore/OnsetCard';
import { dimensionOptions } from '../components/explore/options';
import { OutcomesCard } from '../components/explore/OutcomesCard';
import { StatCards } from '../components/explore/StatCards';
import { TrendCard } from '../components/explore/TrendCard';
import { OUTCOMES, useExploreFilters } from '../lib/exploreFilters';
import { fmtDay, fmtRange, OUTCOME_LABEL, valueLabel } from '../lib/exploreLabels';
import { fmtAsOf, fmtInt } from '../lib/format';
import { useCan } from '../lib/permissions';
import { useApi } from '../lib/useApi';

type DimRow = { value: string; label: string; n_reports: number };

/** Lựa chọn của một dropdown từ /dimensions/{dim}; UNKNOWN nằm sẵn trong danh sách. */
function useDimension(dim: 'manufacturer' | 'product' | 'age_group' | 'sex' | 'outcome') {
  return useApi(() => apiGet('/dimensions/{dim}', { path: { dim }, query: { limit: 200 } }), `dim:${dim}`);
}

function selectFilter(param: string, label: string, dim: string, rows: DimRow[] | undefined, all: string): AnyFilterDef {
  return {
    param,
    label,
    options: [
      { value: '', label: all },
      ...(rows ?? []).map((r) => ({ value: r.value, label: `${valueLabel(dim, r.value)} (${fmtInt(r.n_reports)})` })),
    ],
  };
}

export function Explore() {
  const { params, filters, applied, pending, setParam, setMany, clear, hasAny } = useExploreFilters();
  const technical = useCan('technicalNames');

  // 1) Kỳ hiệu lực: gọi một lần, rồi truyền khoảng ngày tường minh cho MỌI card => cả trang chỉ có một kỳ.
  const period = useApi(
    () => apiGet('/explore/period', { query: { recv_from: applied.recv_from, recv_to: applied.recv_to } }),
    `period:${applied.recv_from ?? ''}:${applied.recv_to ?? ''}`,
  );
  const per = period.data?.data;
  const q: PageQuery | undefined = useMemo(
    () => (per?.current.start && per.current.end ? { ...applied, recv_from: per.current.start, recv_to: per.current.end } : undefined),
    [applied, per],
  );
  const noData = !!per && !per.current.start;

  const trend = useApi(
    () => (q ? apiGet('/explore/trend', { query: q }) : (Promise.resolve(undefined) as never)),
    `trend:${JSON.stringify(q)}`,
  );
  const summary = useApi(
    () => (q ? apiGet('/explore/summary', { query: q }) : (Promise.resolve(undefined) as never)),
    `summary:${JSON.stringify(q)}`,
  );

  const manufacturers = useDimension('manufacturer');
  const products = useDimension('product');
  const ages = useDimension('age_group');
  const sexes = useDimension('sex');
  const outcomes = useDimension('outcome');

  const outcomeRows: DimRow[] =
    outcomes.data?.data ?? OUTCOMES.map((o) => ({ value: o, label: OUTCOME_LABEL[o], n_reports: 0 }));
  const filterDefs: AnyFilterDef[] = [
    // Ô ngày hiện kỳ hiệu lực; sửa một đầu thì đặt cả hai đầu (đầu kia lấy từ kỳ đang hiện), bỏ trống thì về kỳ mặc định.
    {
      param: 'recv_from',
      label: 'Nhận từ',
      kind: 'date',
      min: per?.data_min ?? undefined,
      max: per?.data_max ?? undefined,
      defaultValue: per?.current.start ?? undefined,
      onChange: (v) =>
        setMany(v ? { recv_from: v, recv_to: filters.recv_to ?? per?.current.end ?? undefined } : { recv_from: undefined, recv_to: undefined }),
    },
    {
      param: 'recv_to',
      label: 'đến',
      kind: 'date',
      min: per?.data_min ?? undefined,
      max: per?.data_max ?? undefined,
      defaultValue: per?.current.end ?? undefined,
      onChange: (v) =>
        setMany(v ? { recv_to: v, recv_from: filters.recv_from ?? per?.current.start ?? undefined } : { recv_from: undefined, recv_to: undefined }),
    },
    selectFilter('manufacturer', 'Hãng', 'manufacturer', manufacturers.data?.data, 'Tất cả hãng'),
    selectFilter('product', 'Sản phẩm', 'product', products.data?.data, 'Tất cả sản phẩm'),
    selectFilter('age_group', 'Nhóm tuổi', 'age_group', ages.data?.data, 'Mọi nhóm tuổi'),
    selectFilter('sex', 'Giới tính', 'sex', sexes.data?.data, 'Mọi giới tính'),
    {
      param: 'symptom',
      label: 'Triệu chứng',
      kind: 'combobox',
      placeholder: 'Tìm triệu chứng…',
      fetchOptions: dimensionOptions('symptom'),
    },
    {
      param: 'outcome',
      label: 'Kết cục',
      options: [
        { value: '', label: 'Mọi kết cục' },
        ...outcomeRows
          .filter((r) => (OUTCOMES as readonly string[]).includes(r.value))
          .map((r) => ({ value: r.value, label: `${OUTCOME_LABEL[r.value as (typeof OUTCOMES)[number]]}${r.n_reports ? ` (${fmtInt(r.n_reports)})` : ''}` })),
      ],
    },
  ];

  const ctx: ExploreCtx = { q, noData, applied, params, setParam, period, trend, summary };
  const dateRangeBad = !!filters.recv_from && !!filters.recv_to && filters.recv_from > filters.recv_to;
  const userRange = !!(applied.recv_from || applied.recv_to);

  return (
    <ExploreContext.Provider value={ctx}>
      <div className="explore-head">
        <div>
          <h1>Khám phá báo cáo VAERS</h1>
          <p className="sub">Số báo cáo và phần trăm trong nhóm. Không phải tỷ lệ mắc trên người tiêm.</p>
        </div>
        <div className="explore-asof">
          {period.data?.meta.as_of && (
            <div>
              Cập nhật lúc {fmtAsOf(period.data.meta.as_of)}
              {per?.data_min && per.data_max && <> · Dữ liệu báo cáo {fmtDay(per.data_min)}–{fmtDay(per.data_max)}</>}
            </div>
          )}
          <div>
            Bộ lọc ngày dùng ngày nhận báo cáo{technical ? ' (recvdate)' : ''}, không phải ngày nạp dữ liệu.
          </div>
        </div>
      </div>

      <FilterBar sticky filters={filterDefs} onClear={clear} canClear={hasAny}>
        {pending && <span className="explore-pending">Đang cập nhật…</span>}
      </FilterBar>
      {dateRangeBad && (
        <p className="error" role="alert">
          Ngày bắt đầu đang sau ngày kết thúc.
        </p>
      )}

      {period.error && !dateRangeBad && (
        <p className="error" role="alert">
          Không xác định được kỳ: {period.error}
        </p>
      )}
      {per?.current.start && per.current.end && (
        <p className="explore-period">
          Kỳ: {fmtRange(per.current.start, per.current.end)}
          {per.previous.start && per.previous.end && <>, so với {fmtRange(per.previous.start, per.previous.end)}</>}{' '}
          <small>{userRange ? '(theo bộ lọc ngày)' : '(mặc định theo dữ liệu hiện có)'} · áp dụng cho mọi biểu đồ bên dưới</small>
        </p>
      )}
      {noData && <p className="muted">Kho chưa có báo cáo VAERS nào. Chạy pipeline nạp dữ liệu trước.</p>}

      <ErrorBoundary title="Số liệu tóm tắt">
        <StatCards />
      </ErrorBoundary>
      <ErrorBoundary title="Số báo cáo theo tháng nhận">
        <TrendCard />
      </ErrorBoundary>
      <div className="grid-2">
        <ErrorBoundary title="Triệu chứng thường gặp theo hãng vắc xin">
          <FrequencyCard />
        </ErrorBoundary>
        <ErrorBoundary title="Thời gian từ tiêm đến khởi phát">
          <OnsetCard />
        </ErrorBoundary>
      </div>
      <ErrorBoundary title="Kết cục nghiêm trọng theo triệu chứng">
        <OutcomesCard />
      </ErrorBoundary>
      {/* Hai bản đồ nhiệt luôn rộng hết khung, xếp chồng ở mọi cỡ màn hình: cuộn ngang chỉ là dự phòng trong card. */}
      <ErrorBoundary title="% báo cáo có triệu chứng theo nhóm">
        <GroupCard />
      </ErrorBoundary>
      <ErrorBoundary title="Triệu chứng cùng xuất hiện trong một báo cáo">
        <CooccurrenceCard />
      </ErrorBoundary>
    </ExploreContext.Provider>
  );
}
