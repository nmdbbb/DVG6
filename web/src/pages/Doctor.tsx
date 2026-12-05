import { useMemo, useState } from 'react';
import { Link, Navigate, useSearchParams } from 'react-router-dom';
import { apiGet } from '../api/client';
import type { components } from '../api/schema';
import { DoctorAssistant } from '../components/chat/DoctorAssistant';
import { CreateReview, ONSET_BANDS, SavedReviews, type ReviewScope } from '../components/doctor/SurveillanceReview';
import { VaersReportDetails } from '../components/doctor/VaersReportDetails';
import { EXTRA_FILTERS, IndicatorCards } from '../components/doctor/SurveillanceAnalytics';
import { SignalPanel, type SignalMethod } from '../components/doctor/SurveillanceSignals';
import { FilterBar, type AnyFilterDef } from '../components/FilterBar';
import { StatCard } from '../components/StatCard';
import { ErrorBoundary } from '../components/ErrorBoundary';
import { EdaTab } from '../components/explore/EdaComparison';
import { ExtraEdaTab } from '../components/explore/ExtraEda';
import { ExploreContext, type PageQuery } from '../components/explore/context';
import { SurveillanceAnalysis } from '../components/doctor/SurveillanceAnalysis';
import { surveillanceAnalysisLocation } from '../lib/surveillanceNavigation';
import '../eda.css';
import { dimensionOptions } from '../components/explore/options';
import { useAuth } from '../lib/auth';
import { CHAT_DISCLAIMER } from '../lib/chatLabels';
import { FILTER_KEYS, LOCAL_KEYS, type SharedQuery, useExploreFilters } from '../lib/exploreFilters';
import { DIM_LABEL, fmtDay, fmtPctPts, fmtRange, OUTCOME_LABEL, valueLabel } from '../lib/exploreLabels';
import { fmtAsOf, fmtInt } from '../lib/format';
import { searchSymptomVi, symptomDisplayName, symptomLabel } from '../lib/symptom_vi';
import { useApi } from '../lib/useApi';

type Dashboard = components['schemas']['Surveillance'];
type ReportPage = components['schemas']['ReportPage'];
type View = 'overview' | 'analysis' | 'signals' | 'reports' | 'reviews';
type ScopeLink = (patch?: Partial<SharedQuery>, page?: number) => { pathname: string; search: string };

const TABS: { view: View; label: string }[] = [
  { view: 'overview', label: 'Tổng quan' },
  { view: 'analysis', label: 'Phân tích' },
  { view: 'signals', label: 'Tín hiệu' },
  { view: 'reviews', label: 'Hồ sơ' },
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

function WeeklyChart({ data, link }: { data: Dashboard; link: ScopeLink }) {
  const peak = Math.max(1, ...data.weeks.map((w) => w.reports));
  const power = 10 ** Math.floor(Math.log10(peak / 4));
  const step = ([1, 2, 2.5, 5, 10].find((n) => n * power >= peak / 4) ?? 10) * power;
  const maximum = Math.max(1, Math.ceil(peak / Math.max(1, step))) * Math.max(1, step);
  const ticks = Array.from({ length: maximum / Math.max(1, step) + 1 }, (_, i) => i * Math.max(1, step));
  const labelEvery = Math.max(1, Math.ceil(data.weeks.length / 8));
  return (
    <section className="card surveillance-section">
      <h2>Báo cáo theo tuần</h2>
      <p className="muted chart-copy">Bấm vào cột để xem báo cáo của tuần.</p>
      <div className="surveillance-chart-scroll">
        <div className="surveillance-week-plot" style={{ minWidth: Math.max(300, 58 + data.weeks.length * 24) }}>
          <div className="surveillance-week-scale" aria-hidden="true">
            {ticks.map((count) => (
              <span key={count} style={{ bottom: `${100 * count / maximum}%` }}>{fmtInt(count)}</span>
            ))}
          </div>
          <div className="surveillance-week-grid" aria-hidden="true">
            {ticks.map((count) => <i key={count} style={{ bottom: `${100 * count / maximum}%` }} />)}
          </div>
          <ol className="surveillance-weeks" aria-label="Số báo cáo theo tuần">
          {data.weeks.map((w, i) => {
            const label = `${fmtRange(w.start, w.end)} · ${reportCount(w.reports)}`;
            return (
              <li key={w.start}>
                <Link className="surveillance-week" title={label} aria-label={label}
                  to={link({ recv_from: w.start, recv_to: w.end })}>
                  <span className="surveillance-bar" style={{ height: `${100 * w.reports / maximum}%` }} />
                  <span className="surveillance-week-tip" aria-hidden="true">{label}</span>
                </Link>
                <span className="surveillance-week-date" aria-hidden="true">
                  {i % labelEvery === 0 ? fmtDay(w.start).slice(0, 5) : '\xa0'}
                </span>
              </li>
            );
          })}
          </ol>
        </div>
      </div>
    </section>
  );
}

function ReportList({ data, page, link, scope, keys, signalId, signalMethod, toggle, onCreated }: {
  data: ReportPage;
  page: number;
  link: ScopeLink;
  scope?: ReviewScope;
  keys: number[];
  signalId?: string;
  signalMethod: SignalMethod;
  toggle: (key: number) => void;
  onCreated: () => void;
}) {
  return (
    <section className="card surveillance-section">
      <div className="surveillance-section-head dossier-head">
        <h2>Báo cáo VAERS</h2>
        <p className="scope-count" role="status">{reportCount(data.total)}</p>
      </div>
      {scope && <CreateReview key={JSON.stringify(scope)} scope={scope} keys={keys} signalId={signalId} signalMethod={signalMethod} onCreated={onCreated} />}
      {data.rows.length === 0 && <p>Không có báo cáo trên trang này.</p>}
      <div className="surveillance-reports">
        {data.rows.map((r) => (
          <div key={r.report_key} className="review-report-row">
            {scope && <input type="checkbox" aria-label={`Chọn báo cáo VAERS ${r.report_key}`}
              checked={keys.includes(r.report_key)} onChange={() => toggle(r.report_key)}
              disabled={keys.length >= 100 && !keys.includes(r.report_key)} />}
            <VaersReportDetails report={r} />
          </div>
        ))}
      </div>
      {(page > 1 || data.total > 25) && <nav className="surveillance-pagination" aria-label="Phân trang báo cáo">
        {page > 1 && <Link className="btn-ghost" to={link({}, page - 1)}>Trang trước</Link>}
        <span>Trang {fmtInt(page)} / {fmtInt(Math.max(1, Math.ceil(data.total / 25)))}</span>
        {page * 25 < data.total && <Link className="btn-ghost" to={link({}, page + 1)}>Trang sau</Link>}
      </nav>}
    </section>
  );
}

const IDLE = { data: undefined, error: undefined, loading: false };
const REPORT_DETAILS = ['page', 'co_symptom', 'onset_band', 'signal_id'] as const;

function OverviewDetails({ initiallyOpen }: { initiallyOpen: boolean }) {
  const [open, setOpen] = useState(initiallyOpen);
  return <details className="card surveillance-section" open={open}
    onToggle={(event) => setOpen(event.currentTarget.open)}>
    <summary>Cơ cấu báo cáo và dữ liệu thiếu</summary>
    {open && <ErrorBoundary title="Cơ cấu báo cáo và dữ liệu thiếu"><EdaTab workflow="A0" surveillance /></ErrorBoundary>}
  </details>;
}

export function Doctor() {
  const { session } = useAuth();
  const canReview = session?.role === 'doctor';
  const [selection, setSelection] = useState<{ scope: string; keys: number[] }>({ scope: '', keys: [] });
  const { params, filters, applied, pending, setParam, setMany, hasAny } = useExploreFilters();
  const [, setParams] = useSearchParams();
  const requestedView = params.get('view');
  const view: View = requestedView === 'reports' ? 'reports'
    : TABS.find((tab) => tab.view === requestedView && (canReview || tab.view !== 'reviews'))?.view ?? 'overview';
  const signalId = params.get('signal_id') || undefined;
  const signalMethod: SignalMethod = params.get('signal_method') === 'disproportionality' ? 'disproportionality' : 'temporal';
  const showNoise = view === 'signals' && params.get('signal_mode') === 'noise';
  const [signalRevision, refreshSignals] = useState(0);
  const coSymptom = params.get('co_symptom') || undefined;
  const onsetBand = ONSET_BANDS.find((band) => band === params.get('onset_band'));
  const rawPage = Number(params.get('page'));
  const page = Number.isInteger(rawPage) ? Math.min(100_000, Math.max(1, rawPage)) : 1;
  const invalid = !!(filters.recv_from && filters.recv_to && filters.recv_from > filters.recv_to);
  const valid = !pending && !invalid;
  const rawScope = JSON.stringify(applied);

  const calendar = useApi(() => apiGet('/explore/period', {
    query: {
      recv_from: !invalid ? applied.recv_from : undefined,
      recv_to: !invalid ? applied.recv_to : undefined,
      months: '3',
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
  const defaultSignalWindow = !applied.recv_from && !applied.recv_to;
  const dashboard = useApi(
    async () => view === 'overview' && scope ? apiGet('/surveillance/overview', { query: scope }) : undefined,
    `overview:${view === 'overview'}:${scopeKey}`,
  );
  const reports = useApi(
    async () => view === 'reports' && scope ?
      apiGet('/surveillance/reports', { query: { ...scope, co_symptom: coSymptom, onset_band: onsetBand, page } }) : undefined,
    `reports:${view === 'reports'}:${scopeKey}:${coSymptom}:${onsetBand}:${page}`,
  );
  const signals = useApi(
    async () => view === 'signals' && !showNoise && valid ?
      apiGet('/surveillance/signals', { query: { ...applied, method: signalMethod } }) : undefined,
    `signals:${view === 'signals' && !showNoise}:${valid}:${rawScope}:${signalMethod}:${signalRevision}`,
  );
  const signalView = view === 'signals' && !showNoise;
  const result = signalView ? signals : view === 'reports' ? reports : dashboard;
  const samePeriod = (range: Dashboard['current']) =>
    range.start === scope?.recv_from && range.end === scope.recv_to;
  const overview = dashboard.data?.data;
  const reportPage = reports.data?.data;
  const data = valid && view === 'overview' && !dashboard.loading && overview && samePeriod(overview.current) ? overview : undefined;
  const period = signalView ? (!signals.loading && valid ? signals.data?.data.current : undefined) : dates;
  const navLink = (nextView: View) => {
    const next = new URLSearchParams(params);
    for (const key of REPORT_DETAILS) next.delete(key);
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
      for (const [key, value] of Object.entries({ co_symptom: coSymptom, onset_band: onsetBand, signal_id: signalId })) {
        if (value) next.set(key, value);
      }
    } else next.set('report_origin', view);
    if (nextPage > 1) next.set('page', String(nextPage));
    return { pathname: '/doctor', search: next.toString() };
  };
  const analysisLink = () => {
    const next = new URLSearchParams(navLink('analysis').search);
    next.set('eda', 'A1');
    return { pathname: '/doctor', search: next.toString() };
  };
  const indicatorLink = (view: 'signals' | 'reviews') => {
    const next = new URLSearchParams(navLink(view).search);
    next.delete('signal_mode');
    next.delete('signal_method');
    if (view === 'reviews') next.set('review_status', 'active');
    return { pathname: '/doctor', search: next.toString() };
  };

  const reviewScope = scope ? { ...scope, co_symptom: coSymptom, onset_band: onsetBand } : undefined;
  const selectionKey = JSON.stringify([reviewScope, signalId]);
  const selected = selectionKey === selection.scope ? selection.keys : [];
  const toggle = (key: number) => {
    setSelection((old) => {
      const keys = old.scope === selectionKey ? old.keys : [];
      return {
        scope: selectionKey,
        keys: (keys.includes(key) ? keys.filter((id) => id !== key) : [...keys, key]).slice(0, 100),
      };
    });
  };
  const changeDate = (key: 'recv_from' | 'recv_to', value: string | undefined) => {
    const other = key === 'recv_from' ? 'recv_to' : 'recv_from';
    const fallback = key === 'recv_from' ? period?.end : period?.start;
    setMany({
      [key]: value, [other]: value ? filters[other] ?? fallback ?? undefined : undefined,
      page: undefined, signal_id: undefined,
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
  const hasReportContext = view === 'reports' && !!(coSymptom || onsetBand || signalId || params.get('report_origin'));
  const activeNav = view === 'reports' ? params.get('report_origin') ?? (signalId ? 'signals' : '') : view;

  if (requestedView === 'explore' || requestedView === 'comparison' ||
      (view === 'analysis' && ['noise','A0'].includes(params.get('eda') ?? ''))) {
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
            <span className="surveillance-source" title={calendar.data?.meta.as_of ? `Cập nhật kho ${fmtAsOf(calendar.data.meta.as_of)}` : undefined}>VAERS Hoa Kỳ</span>
            {view !== 'reviews' && !signalView && period &&
              <span>Ngày nhận báo cáo <strong>{periodLabel(period)}</strong></span>}
          </div>
        </header>
        <nav className="surveillance-tabs" aria-label="Giám sát an toàn tiêm chủng">
          {TABS.filter((tab) => canReview || tab.view !== 'reviews').map((tab) =>
            <Link key={tab.view} to={navLink(tab.view)} aria-current={activeNav === tab.view ? 'page' : undefined}>{tab.label}</Link>)}
        </nav>
        {view !== 'reviews' && <div className="surveillance-filters">
          <FilterBar filters={[...dateFilters, ...FILTERS.filter((f) => ['symptom','product'].includes(f.param))]}
            onClear={reset} canClear={hasAny || !!coSymptom || !!onsetBand || !!signalId}
            resetParams={[...REPORT_DETAILS, 'a9s']} />
          <details className="surveillance-extra-filters">
            <summary>Bộ lọc thêm{selectedExtras.some((f) => params.has(f.param)) ? ' · đang áp dụng' : ''}</summary>
            <FilterBar filters={selectedExtras} resetParams={[...REPORT_DETAILS, 'a9s']} />
          </details>
          {applied.exclude_product && <p className="review-active-filters">
            <span>Sản phẩm khác, loại báo cáo có {applied.exclude_product}</span>
            <button type="button" className="btn-ghost" onClick={() => setMany({ exclude_product: undefined, page: undefined, signal_id: undefined })}>Bỏ phạm vi đối chiếu</button>
          </p>}
        </div>}
        {hasReportContext && (
          <p className="review-active-filters">
            {(signalId || activeNav === 'signals') && <span>Từ danh sách tín hiệu</span>}
            {activeNav === 'analysis' && <span>Từ phân tích</span>}
            {activeNav === 'overview' && <span>Từ tổng quan</span>}
            {coSymptom && <span>Đồng báo cáo {symptomLabel(coSymptom)}</span>}
            {onsetBand && <span>Khởi phát {onsetBand} ngày</span>}
            {(coSymptom || onsetBand) && <button type="button" className="btn-ghost"
              onClick={() => setMany({ co_symptom: undefined, onset_band: undefined, page: undefined, signal_id: undefined })}>Bỏ lọc chi tiết</button>}
          </p>
        )}
        {view !== 'reviews' && (invalid ?
          <p className="error" role="alert">Ngày bắt đầu cần trước hoặc trùng ngày kết thúc.</p> :
          !signalView && calendar.error ? <p className="error" role="alert">{calendar.error}</p> :
          pending || (!signalView && calendar.loading) || (['overview','reports'].includes(view) || signalView) && result.loading ?
            <p role="status">Đang tải nhóm báo cáo…</p> :
          (['overview','reports'].includes(view) || signalView) && result.error ? <p className="error" role="alert">{result.error}</p> : null)}
        {!invalid && data && (
          <>
            <div className="surveillance-stats">
              <StatCard label="Báo cáo trong kỳ" value={<Link to={reportLink()}>{fmtInt(data.reports)}</Link>}
                hint={data.previous_reports == null ? undefined : `Kỳ trước · ${fmtInt(data.previous_reports)}`} />
              <StatCard label="Có cờ nghiêm trọng" value={fmtInt(data.serious)}
                hint={data.reports ? fmtPctPts(100 * data.serious / data.reports) + ' số báo cáo' : undefined}
                info="Có ghi nhận nhập viện, đe dọa tính mạng, khuyết tật hoặc tử vong." />
              {canReview && <IndicatorCards query={applied} signalsLink={indicatorLink('signals')} reviewsLink={indicatorLink('reviews')} />}
            </div>
            <div className="surveillance-actions">
              <Link className="btn-primary" to={reportLink()}>Xem báo cáo</Link>
              <Link className="btn-ghost" to={analysisLink()}>Xem biến cố thường gặp</Link>
            </div>
            <WeeklyChart data={data} link={reportLink} />
            <OverviewDetails key={params.get('overview_details')} initiallyOpen={params.get('overview_details') === '1'} />
          </>
        )}
        {!invalid && ctx.noData && view !== 'reviews' && <p className="muted">Kho chưa có báo cáo VAERS.</p>}
        {!invalid && !ctx.noData && view === 'analysis' && <SurveillanceAnalysis />}
        {view === 'signals' && (
          <section aria-label="Nguồn cần rà soát">
            <div className="seg surveillance-signal-mode" role="group" aria-label="Nội dung cần rà soát">
              <button type="button" className={!showNoise ? 'on' : undefined} aria-pressed={!showNoise}
                onClick={() => setParam('signal_mode', undefined)}>Tín hiệu theo nhóm</button>
              <button type="button" className={showNoise ? 'on' : undefined} aria-pressed={showNoise}
                onClick={() => setParam('signal_mode', 'noise')}>Báo cáo bất thường</button>
            </div>
            {!invalid && (showNoise ? <ErrorBoundary title="Báo cáo bất thường"><ExtraEdaTab workflow="noise" surveillance /></ErrorBoundary> :
              <SignalPanel data={!signals.loading && valid ? signals.data?.data : undefined} query={applied}
                method={signalMethod} canUpdate={canReview} refresh={() => refreshSignals((i) => i + 1)}
                onMethod={(method) => setParam('signal_method', method === 'temporal' ? undefined : method)}
                resetDates={() => setMany({ recv_from: undefined, recv_to: undefined })}
                defaultWindow={defaultSignalWindow} />)}
          </section>
        )}
        {view === 'reports' && valid && scope && !reports.loading && reportPage && samePeriod(reportPage.current) && (
          <ReportList data={reportPage} page={page} link={reportLink} scope={canReview ? reviewScope : undefined}
            keys={selected} signalId={signalId} signalMethod={signalMethod} toggle={toggle} onCreated={() => {
              setSelection({ scope: '', keys: [] });
              const next = new URLSearchParams(navLink('reviews').search);
              next.delete('review_status');
              setParams(next);
            }} />
        )}
        {view === 'reviews' && <SavedReviews key={params.get('review_status')}
          activeOnly={params.get('review_status') === 'active'}
          onActiveChange={(value) => setParam('review_status', value ? 'active' : undefined)} />}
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
