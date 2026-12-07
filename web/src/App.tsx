import { Fragment, type ReactNode } from 'react';
import { NavLink, Navigate, Outlet, Route, Routes, useLocation } from 'react-router-dom';
import { ErrorBoundary } from './components/ErrorBoundary';
import { RequireRole } from './components/RequireRole';
import { ThemeToggle } from './components/ThemeToggle';
import { useAuth } from './lib/auth';
import { useDatasetRelease } from './lib/datasetRelease';
import { MODEL_LABEL, useModelReleases } from './lib/modelRelease';
import { fmtDateTime } from './lib/format';
import { homeFor, ROLE_LABEL, ROLE_ROUTES } from './lib/permissions';
import { Admin } from './pages/Admin';
import { Analysis } from './pages/Analysis';
import { Catalog } from './pages/Catalog';
import { Chat } from './pages/Chat';
import { Doctor } from './pages/Doctor';
import { DataIngestion } from './pages/DataIngestion';
import { DataProcessing } from './pages/DataProcessing';
import { Eda } from './pages/Eda';
import { DataPublishing } from './pages/DataPublishing';
import { Explore } from './pages/Explore';
import { Login } from './pages/Login';
import { ModelEda, ModelPublish, ModelTrain } from './pages/Models';
import { Overview } from './pages/Overview';
import { Pipeline } from './pages/Pipeline';

// Trang theo path. Ai được vào do lib/permissions.ts quyết định (RequireRole + menu cùng đọc ở đó).
const PAGES: Record<string, ReactNode> = {
  '/doctor': (
    <ErrorBoundary title="Giám sát an toàn tiêm chủng">
      <Doctor />
    </ErrorBoundary>
  ),
  '/admin': (
    <ErrorBoundary title="Trung tâm vận hành dữ liệu">
      <Admin />
    </ErrorBoundary>
  ),
  '/chat': (
    <ErrorBoundary title="Trợ lý hỏi đáp dữ liệu">
      <Chat />
    </ErrorBoundary>
  ),
  '/overview': <Overview />,
  '/data-ingestion': <DataIngestion />,
  '/data-processing': <DataProcessing />,
  '/eda': (
    <ErrorBoundary title="Tổng quan dữ liệu">
      <Eda />
    </ErrorBoundary>
  ),
  '/pipeline': <Pipeline />,
  '/catalog': <Catalog />,
  '/data-publishing': <DataPublishing />,
  '/models/eda': <ErrorBoundary title="EDA mô hình"><ModelEda /></ErrorBoundary>,
  '/models/train': <ErrorBoundary title="Train lại mô hình"><ModelTrain /></ErrorBoundary>,
  '/models/publish': <ErrorBoundary title="Công bố mô hình"><ModelPublish /></ErrorBoundary>,
  // Ranh giới lỗi cấp trang: lỗi ngoài các card vẫn không làm trắng cả ứng dụng (menu còn dùng được).
  '/explore': (
    <ErrorBoundary title="Khám phá báo cáo VAERS">
      <Explore />
    </ErrorBoundary>
  ),
  '/analysis': (
    <ErrorBoundary title="Kết quả phân tích">
      <Analysis />
    </ErrorBoundary>
  ),
};

function Shell() {
  const { session, logout } = useAuth();
  const { pathname, search } = useLocation();
  const dataset = useDatasetRelease(session?.role === 'doctor');
  const models = useModelReleases(session?.role === 'doctor');
  if (!session) return <Navigate to="/login" replace state={{ from: { pathname, search } }} />;
  return (
    <div className="shell">
      <nav className={`side${session.role === 'admin' ? ' side-admin' : ''}`}>
        <div className="brand">
          {session.role === 'admin' ? 'Cổng quản trị dữ liệu VAERS' : <>QTDL<span>warehouse</span></>}
        </div>
        {session.role === 'admin' && <div className="side-subtitle">Không gian làm việc quản trị dữ liệu</div>}
        {session.role !== 'admin' && <div className="role-badge">Vai trò: {ROLE_LABEL[session.role]}</div>}
        <div className="who">{session.displayName}</div>
        {dataset.version && (
          <div className="who dataset-version" title={dataset.version}>
            Dữ liệu {dataset.version}
            {dataset.newer && !dataset.prompt && (
              <button type="button" className="link" onClick={dataset.update}>Cập nhật</button>
            )}
          </div>
        )}
        {ROLE_ROUTES[session.role].map((n, i, all) => (
          <Fragment key={n.path}>
            {n.group && n.group !== all[i - 1]?.group && <div className="side-group">{n.group}</div>}
            <NavLink to={n.path} className={({ isActive }) => (isActive ? 'active' : undefined)}>
              {n.icon && <span className="side-icon" aria-hidden="true">{n.icon}</span>}
              {n.label}
            </NavLink>
          </Fragment>
        ))}
        <ThemeToggle />
        <button type="button" className="logout" onClick={logout}>
          Đăng xuất
        </button>
      </nav>
      <main>
        {dataset.prompt && dataset.newer && (
          <div className="release-banner" role="status">
            <span>
              Có phiên bản dữ liệu mới <strong>{dataset.newer.version}</strong> · {fmtDateTime(dataset.newer.created_at)}
            </span>
            <button type="button" onClick={dataset.update}>Cập nhật</button>
            <button type="button" className="btn-ghost" onClick={dataset.keep}>Dùng tiếp</button>
          </div>
        )}
        {dataset.switchedFrom && (
          <div className="release-banner" role="status">
            <span>Phiên bản {dataset.switchedFrom} đã ngừng phục vụ. Đã chuyển sang {dataset.version}.</span>
            <button type="button" className="btn-ghost" onClick={dataset.clearSwitched}>Đóng</button>
          </div>
        )}
        {models.prompts.map(({ kind, release }) => (
          <div key={kind} className="release-banner" role="status">
            <span>
              Có mô hình {MODEL_LABEL[kind]} mới <strong>{release.version.slice(0, 8)}</strong>
              {release.published_at && <> · {fmtDateTime(release.published_at)}</>}
            </span>
            <button type="button" onClick={() => models.update(kind)}>Cập nhật</button>
            <button type="button" className="btn-ghost" onClick={() => models.keep(kind)}>Dùng tiếp</button>
          </div>
        ))}
        {models.switched.length > 0 && (
          <div className="release-banner" role="status">
            <span>{models.switched.map((s) => `Mô hình ${MODEL_LABEL[s.kind]} ${s.from.slice(0, 8)} đã ngừng phục vụ, chuyển sang ${s.to.slice(0, 8)}.`).join(' ')}</span>
            <button type="button" className="btn-ghost" onClick={models.clearSwitched}>Đóng</button>
          </div>
        )}
        <Outlet key={`${dataset.epoch}:${models.epoch}`} />
      </main>
    </div>
  );
}

function Home() {
  const { session } = useAuth();
  return <Navigate to={session ? homeFor(session.role) : '/login'} replace />;
}

export function App() {
  return (
    <Routes>
      <Route path="/login" element={<Login />} />
      <Route element={<Shell />}>
        {Object.entries(PAGES).map(([path, page]) => (
          <Route key={path} path={path} element={<RequireRole path={path}>{page}</RequireRole>} />
        ))}
      </Route>
      <Route path="*" element={<Home />} />
    </Routes>
  );
}
