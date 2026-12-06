import { useMemo, type ReactNode } from 'react';
import { Link, Navigate, useLocation } from 'react-router-dom';
import { apiGet } from '../api/client';
import { ErrorBoundary } from '../components/ErrorBoundary';
import { FilterBar, type AnyFilterDef } from '../components/FilterBar';
import { ExploreContext, type ExploreCtx, type PageQuery } from '../components/explore/context';
import { EDA_TABS, EdaTab } from '../components/explore/EdaComparison';
import { EXTRA_TABS, ExtraEdaTab, isExtraWorkflow } from '../components/explore/ExtraEda';
import '../eda.css';
import { dimensionOptions } from '../components/explore/options';
import { OUTCOMES, useExploreFilters } from '../lib/exploreFilters';
import { fmtDay, fmtRange, valueLabel } from '../lib/exploreLabels';
import { fmtAsOf, fmtInt } from '../lib/format';
import { useAuth } from '../lib/auth';
import { surveillanceAnalysisLocation } from '../lib/surveillanceNavigation';
import { useCan } from '../lib/permissions';
import { useApi } from '../lib/useApi';

const TABS = [...EDA_TABS, ...EXTRA_TABS].sort((a, b) => {
  if (a.id === 'noise') return 1;
  if (b.id === 'noise') return -1;
  return Number(a.id.slice(1)) - Number(b.id.slice(1));
});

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
  const { session } = useAuth();
  const { search } = useLocation();
  return session?.role === 'doctor' ? <Navigate to={surveillanceAnalysisLocation(search, 'A0')} replace /> : (
    <ExploreShell
      tabs={TABS}
      title="Phân tích mở rộng"
      subtitle="Số báo cáo và phần trăm trong nhóm. Không phải tỷ lệ mắc trên người tiêm."
      tabLabel={(item) => `${item.id !== 'noise' ? `${item.id} · ` : ''}${item.title}`}
      render={(id) => (isExtraWorkflow(id) ? <ExtraEdaTab workflow={id} /> : <EdaTab workflow={id as (typeof EDA_TABS)[number]['id']} />)}
    />
  );
}

export interface ShellTab {
  id: string;
  title: string;
}

/**
 * Khung dùng chung của các trang EDA: bộ lọc, kỳ hiệu lực, context cho card và thanh tab (`?eda=`).
 * Tab có id `A0` được nạp thêm trend/summary. `compact` bỏ các dòng chú thích phụ.
 */
export function ExploreShell({ tabs, title, subtitle, tabLabel = (t) => t.title, render, compact = false, periodOnly = false, aside, embedded = false }: {
  tabs: ShellTab[];
  title: string;
  subtitle?: string;
  tabLabel?: (tab: ShellTab) => string;
  render: (id: string) => ReactNode;
  compact?: boolean;
  /** Chỉ giữ ô ngày trên thanh lọc. */
  periodOnly?: boolean;
  aside?: ReactNode;
  /** Nhúng vào trang khác: bỏ phần tiêu đề. */
  embedded?: boolean;
}) {
  const { params, filters, applied, pending, setParam, setMany, clear, hasAny } = useExploreFilters();
  const technical = useCan('technicalNames');
  const tab = tabs.find((item) => item.id === params.get('eda')) ?? tabs[0];

  // 1) Kỳ hiệu lực: gọi một lần, rồi truyền khoảng ngày tường minh cho MỌI card => cả trang chỉ có một kỳ.
  const period = useApi(
    () => apiGet('/explore/period', { query: { recv_from: applied.recv_from, recv_to: applied.recv_to, months: '1' } }),
    `period:${applied.recv_from ?? ''}:${applied.recv_to ?? ''}`,
  );
  const per = period.data?.data;
  const q: PageQuery | undefined = useMemo(
    () => (!pending && !period.loading && per?.current.start && per.current.end ? { ...applied, recv_from: per.current.start, recv_to: per.current.end } : undefined),
    [applied, per, pending, period.loading],
  );
  const noData = !!per && !per.current.start;

  const trend = useApi(
    () => (q && tab.id === 'A0' ? apiGet('/explore/trend', { query: q }) : (Promise.resolve(undefined) as never)),
    `trend:${tab.id === 'A0'}:${JSON.stringify(q)}`,
  );
  const summary = useApi(
    () => (q && tab.id === 'A0' ? apiGet('/explore/summary', { query: q }) : (Promise.resolve(undefined) as never)),
    `summary:${tab.id === 'A0'}:${JSON.stringify(q)}`,
  );

  const manufacturers = useDimension('manufacturer');
  const products = useDimension('product');
  const ages = useDimension('age_group');
  const sexes = useDimension('sex');
  const outcomes = useDimension('outcome');

  const outcomeRows: DimRow[] =
    outcomes.data?.data ?? [];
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
          .map((r) => ({ value: r.value, label: `${r.label}${r.n_reports ? ` (${fmtInt(r.n_reports)})` : ''}` })),
      ],
    },
  ];

  const ctx: ExploreCtx = { q, noData, applied, params, setParam, period, trend, summary };
  const dateRangeBad = !!filters.recv_from && !!filters.recv_to && filters.recv_from > filters.recv_to;
  const userRange = !!(applied.recv_from || applied.recv_to);

  return (
    <ExploreContext.Provider value={ctx}>
      {!embedded && <div className="explore-head">
        <div>
          <h1>{title}</h1>
          {subtitle && <p className="sub">{subtitle}</p>}
        </div>
        <div className="explore-asof">
          {period.data?.meta.as_of && (
            <div>
              Cập nhật lúc {fmtAsOf(period.data.meta.as_of)}
              {per?.data_min && per.data_max && <> · Dữ liệu báo cáo {fmtDay(per.data_min)}–{fmtDay(per.data_max)}</>}
            </div>
          )}
          {aside}
          {!compact && (
            <div>
              Bộ lọc ngày dùng ngày nhận báo cáo{technical ? ' (recvdate)' : ''}, không phải ngày nạp dữ liệu.
            </div>
          )}
        </div>
      </div>}

      <FilterBar sticky filters={periodOnly ? filterDefs.slice(0, 2) : filterDefs} onClear={clear} canClear={hasAny}>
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
          {per.previous.start && per.previous.end && per.data_min && per.data_max &&
            per.previous.start >= per.data_min && per.current.end <= per.data_max &&
            <>, so với {fmtRange(per.previous.start, per.previous.end)}</>}{' '}
          {!compact && <small>{userRange ? '(theo bộ lọc ngày)' : '(mặc định theo dữ liệu hiện có)'} · áp dụng cho mọi biểu đồ bên dưới</small>}
        </p>
      )}
      {noData && <p className="muted">Kho chưa có báo cáo VAERS nào. Chạy pipeline nạp dữ liệu trước.</p>}

      <nav className="eda-tabs" aria-label="Các phân tích EDA">
        {tabs.map((item) => {
          const next = new URLSearchParams(params);
          next.set('eda', item.id);
          return <Link key={item.id} to={{ search: next.toString() }}
            aria-current={tab.id === item.id ? 'page' : undefined}>{tabLabel(item)}</Link>;
        })}
      </nav>
      {!dateRangeBad && <ErrorBoundary key={tab.id} title={tab.title}>{render(tab.id)}</ErrorBoundary>}
    </ExploreContext.Provider>
  );
}
