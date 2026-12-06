import type { ReactNode } from 'react';
import { NavLink, Navigate, Outlet, Route, Routes, useLocation } from 'react-router-dom';
import { ErrorBoundary } from './components/ErrorBoundary';
import { RequireRole } from './components/RequireRole';
import { ThemeToggle } from './components/ThemeToggle';
import { useAuth } from './lib/auth';
import { homeFor, ROLE_LABEL, ROLE_ROUTES } from './lib/permissions';
import { Admin } from './pages/Admin';
import { Analysis } from './pages/Analysis';
import { Catalog } from './pages/Catalog';
import { Chat } from './pages/Chat';
import { Doctor } from './pages/Doctor';
import { DataIngestion } from './pages/DataIngestion';
import { DataProcessing } from './pages/DataProcessing';
import { DataPublishing } from './pages/DataPublishing';
import { Explore } from './pages/Explore';
import { Login } from './pages/Login';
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
  '/pipeline': <Pipeline />,
  '/catalog': <Catalog />,
  '/data-publishing': <DataPublishing />,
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
        {ROLE_ROUTES[session.role].map((n) => (
          <NavLink key={n.path} to={n.path} className={({ isActive }) => (isActive ? 'active' : undefined)}>
            {n.icon && <span className="side-icon" aria-hidden="true">{n.icon}</span>}
            {n.label}
          </NavLink>
        ))}
        <ThemeToggle />
        <button type="button" className="logout" onClick={logout}>
          Đăng xuất
        </button>
      </nav>
      <main>
        <Outlet />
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
