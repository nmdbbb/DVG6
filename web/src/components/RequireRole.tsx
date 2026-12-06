import type { ReactNode } from 'react';
import { Navigate, useLocation } from 'react-router-dom';
import { useAuth } from '../lib/auth';
import { canAccess } from '../lib/permissions';
import { Forbidden } from '../pages/Forbidden';

/** Chặn ở cấp route: chưa đăng nhập → /login; sai vai → trang "Không có quyền truy cập" (không chuyển hướng). */
export function RequireRole({ path, children }: { path: string; children: ReactNode }) {
  const { session } = useAuth();
  const loc = useLocation();
  if (!session) return <Navigate to="/login" replace state={{ from: { pathname: loc.pathname, search: loc.search } }} />;
  if (!canAccess(session.role, path)) return <Forbidden />;
  return <>{children}</>;
}
