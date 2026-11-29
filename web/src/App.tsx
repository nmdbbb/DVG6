import type { ReactNode } from 'react';
import { NavLink, Navigate, Outlet, Route, Routes } from 'react-router-dom';
import { ErrorBoundary } from './components/ErrorBoundary';
import { RequireRole } from './components/RequireRole';
import { useAuth } from './lib/auth';
import { homeFor, ROLE_LABEL, ROLE_ROUTES } from './lib/permissions';
import { Catalog } from './pages/Catalog';
import { Explore } from './pages/Explore';
import { Login } from './pages/Login';
import { Overview } from './pages/Overview';
import { Pipeline } from './pages/Pipeline';
import { Placeholder } from './pages/Placeholder';

// Trang theo path. Ai được vào do lib/permissions.ts quyết định (RequireRole + menu cùng đọc ở đó).
const PAGES: Record<string, ReactNode> = {
  '/doctor': (
    <Placeholder title="Tra cứu triệu chứng" milestone="phần sau" todo="Bác sĩ tra cứu triệu chứng sau tiêm." />
  ),
  '/admin': (
    <Placeholder
      title="Trung tâm vận hành"
      milestone="phần sau"
      todo="Tổng hợp pipeline, chất lượng dữ liệu, mô hình."
    />
  ),
  '/chat': <Placeholder title="Trợ lý" milestone="phần sau" todo="Trợ lý hỏi đáp trên dữ liệu đã công bố." />,
  '/overview': <Overview />,
  '/pipeline': <Pipeline />,
  '/catalog': <Catalog />,
  // Ranh giới lỗi cấp trang: lỗi ngoài các card vẫn không làm trắng cả ứng dụng (menu còn dùng được).
  '/explore': (
    <ErrorBoundary title="Khám phá báo cáo VAERS">
      <Explore />
    </ErrorBoundary>
  ),
  '/analysis': (
    <Placeholder
      title="Phân tích"
      milestone="M6"
      todo="Tương quan, regression đã tính sẵn từ notebook, đọc qua /analysis/*."
    />
  ),
};

function Shell() {
  const { session, logout } = useAuth();
  if (!session) return <Navigate to="/login" replace />;
  return (
    <div className="shell">
      <nav className="side">
        <div className="brand">
          QTDL<span>warehouse</span>
        </div>
        <div className="role-badge">Vai trò: {ROLE_LABEL[session.role]}</div>
        <div className="who">{session.displayName}</div>
        {ROLE_ROUTES[session.role].map((n) => (
          <NavLink key={n.path} to={n.path} className={({ isActive }) => (isActive ? 'active' : undefined)}>
            {n.label}
          </NavLink>
        ))}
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
