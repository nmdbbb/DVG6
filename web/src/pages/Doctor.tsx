import { useMemo } from 'react';
import { Link, Navigate, useLocation, useSearchParams } from 'react-router-dom';
import { apiGet, apiGetJson } from '../api/client';
import type { components } from '../api/schema';
import { DoctorAssistant } from '../components/chat/DoctorAssistant';
import { ONSET_BANDS } from '../components/doctor/SurveillanceReview';
import { type OverviewReturn } from '../components/doctor/SurveillanceOverview';
import { VaersReportDetails } from '../components/doctor/VaersReportDetails';
import { SymptomClusters } from '../components/doctor/SymptomClusters';
import { EXTRA_FILTERS } from '../components/doctor/SurveillanceAnalytics';
import { FilterBar, type AnyFilterDef } from '../components/FilterBar';
import { ErrorBoundary } from '../components/ErrorBoundary';
import { ExploreContext, type PageQuery } from '../components/explore/context';
import { SurveillanceAnalysis } from '../components/doctor/SurveillanceAnalysis';
import { edaFits, surveillanceAnalysisLocation } from '../lib/surveillanceNavigation';
import '../eda.css';
import { dimensionOptions } from '../components/explore/options';
import { CHAT_DISCLAIMER } from '../lib/chatLabels';
import { FILTER_KEYS, LOCAL_KEYS, type SharedQuery, useExploreFilters } from '../lib/exploreFilters';
import { DIM_LABEL, fmtRange, OUTCOME_LABEL, valueLabel } from '../lib/exploreLabels';
import { fmtAsOf, fmtInt } from '../lib/format';
import { searchSymptomVi, symptomDisplayName, symptomLabel } from '../lib/symptom_vi';
import { useApi } from '../lib/useApi';
import { Eda } from './Eda';

type Dashboard = components['schemas']['Surveillance'];
type ReportPage = components['schemas']['ReportPage'];
type View = 'overview' | 'analysis' | 'clusters' | 'reports';
type ScopeLink = (patch?: Partial<SharedQuery>, page?: number) => { pathname: string; search: string };

const TABS: { view: View; label: string }[] = [
  { view: 'overview', label: 'Tổng quan' },
  { view: 'analysis', label: 'Kết cục nghiêm trọng' },
  { view: 'clusters', label: 'Cụm triệu chứng' },
];

const selectSymptom = dimensionOptions('symptom', 30);
async function symptoms(query: string) {
  const results = await selectSymptom(query);
  const local = searchSymptomVi(query).filter((name) => !results.some(({ value }) => value === name));
  return [...local, ...results.map(({ value }) => value)].map((value) => ({ value, label: symptomLabel(value) }));
}

function dimension(name: 'manufacturer' | 'product' | 'age_group' | 'sex') {
  return async (query: string) =>
    (await dimensionOptions(name, 30)(query)).map(({ value }) => ({ value, label: valueLabel(name, value) }));
}

const FILTERS: AnyFilterDef[] = [
  { param: 'symptom', label: 'Biến cố', kind: 'combobox', fetchOptions: symptoms, valueLabel: symptomDisplayName, placeholder: 'Tìm theo tên MedDRA…' },
  ...(['manufacturer', 'product', 'age_group', 'sex'] as const).map((name): AnyFilterDef => ({
    param: name, label: DIM_LABEL[name], kind: 'combobox', fetchOptions: dimension(name),
    valueLabel: (value) => valueLabel(name, value), placeholder: 'Tất cả',
  })),
  {
    param: 'outcome', label: 'Kết cục',
    options: [{ value: '', label: 'Tất cả' }, ...Object.entries(OUTCOME_LABEL).map(([value, label]) => ({ value, label }))],
  },
];

function periodLabel(period: { start: string | null; end: string | null }) {
  return period.start && period.end ? fmtRange(period.start, period.end) : 'Chưa có kỳ dữ liệu';
}

function reportCount(n: number) {
  return `${fmtInt(n)} báo cáo`;
}

function ReportList({ data, page, link, returnTo }: {
  data: ReportPage;
  page: number;
  link: ScopeLink;
  returnTo: OverviewReturn | undefined;
}) {
  return (
    <section className="card surveillance-section">
      <div className="surveillance-section-head dossier-head">
        <h2>Báo cáo VAERS</h2>
        <p className="scope-count" role="status">{reportCount(data.total)}</p>
      </div>
      {data.rows.length === 0 && <p>Không có báo cáo trên trang này.</p>}
      <div className="surveillance-reports">
        {data.rows.map((r) => (
          <div key={r.report_key} className="review-report-row">
            <VaersReportDetails report={r} />
          </div>
        ))}
      </div>
      {(page > 1 || data.total > 25) && <nav className="surveillance-pagination" aria-label="Phân trang báo cáo">
        {page > 1 && <Link className="btn-ghost" to={link({}, page - 1)} state={returnTo}>Trang trước</Link>}
        <span>Trang {fmtInt(page)} / {fmtInt(Math.max(1, Math.ceil(data.total / 25)))}</span>
        {page * 25 < data.total && <Link className="btn-ghost" to={link({}, page + 1)} state={returnTo}>Trang sau</Link>}
      </nav>}
    </section>
  );
}

const IDLE = { data: undefined, error: undefined, loading: false };
const REPORT_DETAILS = ['page', 'co_symptom', 'onset_band', 'cluster_id'] as const;

export function Doctor() {
  const { params, filters, applied, pending, setParam, setMany, hasAny } = useExploreFilters();
  const [, setParams] = useSearchParams();
  const location = useLocation();
  const overviewReturn = location.state as OverviewReturn | undefined;
  const requestedView = params.get('view');
  const view: View = requestedView === 'reports' ? 'reports'
    : TABS.find((tab) => tab.view === requestedView)?.view ?? 'overview';
  const clusterId = params.get('cluster_id') || undefined;
  const uc8Version = params.get('uc8_version') || undefined;
  const coSymptom = params.get('co_symptom') || undefined;
  const onsetBand = ONSET_BANDS.find((band) => band === params.get('onset_band'));
  const rawPage = Number(params.get('page'));
  const page = Number.isInteger(rawPage) ? Math.min(100_000, Math.max(1, rawPage)) : 1;
  const invalid = !!(filters.recv_from && filters.recv_to && filters.recv_from > filters.recv_to);
  const valid = !pending && !invalid;

  // Phiên bản dữ liệu trang đang đọc (bản quản trị viên phát hành). Quản trị viên đọc kho trực tiếp: serving = null.
  const dataset = useApi(
    () => apiGetJson<{ data: { serving: string | null; releases: { version: string; created_at: string }[] } }>('/dataset-releases'),
    'dataset-releases',
  ).data?.data;
  const serving = dataset?.releases.find((r) => r.version === dataset.serving);
  const calendar = useApi(() => apiGet('/explore/period', {
    query: {
      recv_from: !invalid ? applied.recv_from : undefined,
      recv_to: !invalid ? applied.recv_to : undefined,
      months: '1',
    },
  }), JSON.stringify([invalid, applied.recv_from, applied.recv_to]));
  const resolved = calendar.data?.data.current;
  const dates = !calendar.loading && resolved &&
    (!applied.recv_from || applied.recv_from === resolved.start) &&
    (!applied.recv_to || applied.recv_to === resolved.end) ? resolved : undefined;
  const scope: PageQuery | undefined = useMemo(() =>
    valid && dates?.start && dates.end ? { ...applied, recv_from: dates.start, recv_to: dates.end } : undefined,
  [valid, applied, dates]);
  const scopeKey = JSON.stringify(scope);
  const reports = useApi(
    async () => view === 'reports' && scope ?
      apiGet('/surveillance/reports', { query: { ...scope, co_symptom: coSymptom, onset_band: onsetBand, cluster_id: clusterId, uc8_version: uc8Version, page } }) : undefined,
    `reports:${view === 'reports'}:${scopeKey}:${coSymptom}:${onsetBand}:${clusterId}:${uc8Version}:${page}`,
  );
  const result = reports;
  const samePeriod = (range: Dashboard['current']) =>
    range.start === scope?.recv_from && range.end === scope.recv_to;
  const reportPage = reports.data?.data;
  const period = dates;
  const navLink = (nextView: View) => {
    const next = new URLSearchParams(params);
    for (const key of REPORT_DETAILS) next.delete(key);
    next.delete('uc8_version');
    if (nextView !== view) next.delete('eda');
    if (nextView !== 'reports') next.delete('report_origin');
    if (nextView === 'overview') next.delete('view');
    else next.set('view', nextView);
    return { pathname: '/doctor', search: next.toString() };
  };
  const reportLink: ScopeLink = (patch = {}, nextPage = 1) => {
    const next = new URLSearchParams(navLink('reports').search);
    for (const [key, value] of Object.entries({ ...scope, ...patch })) {
      if (value) next.set(key, value);
      else next.delete(key);
    }
    if (view === 'reports') {
      for (const [key, value] of Object.entries({ co_symptom: coSymptom, onset_band: onsetBand, cluster_id: clusterId, uc8_version: uc8Version })) {
        if (value) next.set(key, value);
      }
    } else next.set('report_origin', view);
    if (nextPage > 1) next.set('page', String(nextPage));
    return { pathname: '/doctor', search: next.toString() };
  };
  const clusterReportLink = (id: string, window: Partial<SharedQuery>) => {
    const next = new URLSearchParams(reportLink(window).search);
    next.set('cluster_id', id);
    return { pathname: '/doctor', search: next.toString() };
  };
  const changeDate = (key: 'recv_from' | 'recv_to', value: string | undefined) => {
    const other = key === 'recv_from' ? 'recv_to' : 'recv_from';
    const fallback = key === 'recv_from' ? period?.end : period?.start;
    setMany({
      [key]: value, [other]: value ? filters[other] ?? fallback ?? undefined : undefined,
      page: undefined,
    });
  };
  const dateFilters: AnyFilterDef[] = [
    { param: 'recv_from', label: 'Nhận từ', kind: 'date', defaultValue: period?.start ?? undefined,
      onChange: (value) => changeDate('recv_from', value) },
    { param: 'recv_to', label: 'Nhận đến', kind: 'date', defaultValue: period?.end ?? undefined,
      onChange: (value) => changeDate('recv_to', value) },
  ];
  const reset = () => setParams((old) => {
    const next = new URLSearchParams(old);
    for (const key of [...FILTER_KEYS, ...LOCAL_KEYS, ...REPORT_DETAILS]) next.delete(key);
    return next;
  }, { replace: true });
  const selectedExtras = FILTERS.filter((f) => !['symptom','product'].includes(f.param)).concat(EXTRA_FILTERS);
  const hasReportContext = view === 'reports' && !!(coSymptom || onsetBand || clusterId || uc8Version || params.get('report_origin'));
  const activeNav = view === 'reports' ? params.get('report_origin') ?? (uc8Version ? 'analysis' : clusterId ? 'clusters' : '') : view;

  if (requestedView === 'explore' || requestedView === 'comparison' ||
      (view !== 'reports' && !edaFits(view, params.get('eda')))) {
    return <Navigate to={surveillanceAnalysisLocation(params.toString())} replace />;
  }

  const ctx = { q: scope, noData: !!calendar.data && !calendar.data.data.current.start,
    applied, params, setParam, period: calendar, trend: IDLE, summary: IDLE };

  return (
    <ExploreContext.Provider value={ctx}>
    <div className="doctor-page surveillance">
      <div className="doctor-content">
        <header className="surveillance-head">
          <h1>Giám sát an toàn tiêm chủng</h1>
          <div className="surveillance-scope">
            <span className="surveillance-source">VAERS Hoa Kỳ</span>
            {serving
              ? <span title={serving.version}>Phiên bản <strong>{serving.version}</strong> · phát hành {fmtAsOf(serving.created_at)}</span>
              : calendar.data?.meta.as_of && <span>Cập nhật kho <strong>{fmtAsOf(calendar.data.meta.as_of)}</strong></span>}
            {period && view === 'reports' &&
              <span>Ngày nhận báo cáo <strong>{periodLabel(period)}</strong></span>}
          </div>
        </header>
        <nav className="surveillance-tabs" aria-label="Giám sát an toàn tiêm chủng">
          {TABS.map((tab) =>
            <Link key={tab.view} to={navLink(tab.view)} aria-current={activeNav === tab.view ? 'page' : undefined}>{tab.label}</Link>)}
        </nav>
        {(view === 'reports' || view === 'clusters') && <div className="surveillance-filters">
          <FilterBar filters={[...(view === 'clusters' ? [] : dateFilters), ...FILTERS.filter((f) => ['symptom','product'].includes(f.param))]}
            onClear={reset} canClear={hasAny || !!coSymptom || !!onsetBand}
            resetParams={[...REPORT_DETAILS, 'a9s']} />
          <details className="surveillance-extra-filters">
            <summary>Bộ lọc thêm{selectedExtras.some((f) => params.has(f.param)) ? ' · đang áp dụng' : ''}</summary>
            <FilterBar filters={selectedExtras} resetParams={[...REPORT_DETAILS, 'a9s']} />
          </details>
          {applied.exclude_product && <p className="review-active-filters">
            <span>Sản phẩm khác, loại báo cáo có {applied.exclude_product}</span>
            <button type="button" className="btn-ghost" onClick={() => setMany({ exclude_product: undefined, page: undefined })}>Bỏ phạm vi đối chiếu</button>
          </p>}
        </div>}
        {hasReportContext && (
          <p className="review-active-filters">
            {activeNav === 'analysis' && (uc8Version ?
              <Link to={navLink('analysis')}>Về phân tích kết cục nghiêm trọng</Link> : <span>Từ phân tích</span>)}
            {clusterId && <><span>Từ cụm triệu chứng</span><Link to={navLink('clusters')}>Về danh sách cụm</Link></>}
            {activeNav === 'overview' && (overviewReturn?.overviewSearch != null ?
              <Link to={{ pathname: '/doctor', search: overviewReturn.overviewSearch }}>Về Tổng quan</Link> : <span>Từ tổng quan</span>)}
            {coSymptom && <span>Đồng báo cáo {symptomLabel(coSymptom)}</span>}
            {onsetBand && <span>Khởi phát {onsetBand} ngày</span>}
            {(coSymptom || onsetBand) && <button type="button" className="btn-ghost"
              onClick={() => setMany({ co_symptom: undefined, onset_band: undefined, page: undefined })}>Bỏ lọc chi tiết</button>}
          </p>
        )}
        {view === 'overview' ? null : invalid ?
          <p className="error" role="alert">Ngày bắt đầu cần trước hoặc trùng ngày kết thúc.</p> :
          calendar.error ? <p className="error" role="alert">{calendar.error}</p> :
          pending || calendar.loading || ['overview','reports'].includes(view) && result.loading ?
            <p role="status">Đang tải nhóm báo cáo…</p> :
          ['overview','reports'].includes(view) && result.error ? <p className="error" role="alert">{result.error}</p> : null}
        {view === 'overview' && <Eda embedded />}
        {!invalid && ctx.noData && view !== 'overview' && <p className="muted">Kho chưa có báo cáo VAERS.</p>}
        {!invalid && !ctx.noData && view === 'analysis' && <SurveillanceAnalysis />}
        {view === 'clusters' && valid && <ErrorBoundary title="Cụm triệu chứng">
          <SymptomClusters query={{ ...applied, recv_from: undefined, recv_to: undefined }} reportLink={clusterReportLink} />
        </ErrorBoundary>}
        {view === 'reports' && valid && scope && !reports.loading && reportPage && samePeriod(reportPage.current) && (
          <ReportList data={reportPage} page={page} link={reportLink} returnTo={overviewReturn} />
        )}
        <p className="surveillance-note muted">{CHAT_DISCLAIMER}</p>
      </div>
      <aside className="doctor-assistant card" aria-labelledby="doctor-assistant-title">
        <h2 id="doctor-assistant-title">Trợ lý AI</h2>
        <DoctorAssistant embedded />
      </aside>
    </div>
    </ExploreContext.Provider>
  );
}
