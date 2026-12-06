// Nguồn duy nhất cho route và menu theo vai trò. Thêm trang mới: chỉ sửa file này.
import type { Role } from '../api/client';
import { useAuth } from './auth';

export type Feature = 'technicalNames' | 'modelMonitoring' | 'adminTools';

export interface RouteDef {
  path: string;
  label: string;
  icon?: string;
}

export const ROLE_LABEL: Record<Role, string> = {
  doctor: 'Bác sĩ',
  admin: 'Quản trị dữ liệu',
};

export const ROLE_ROUTES: Record<Role, RouteDef[]> = {
  doctor: [
    { path: '/doctor', label: 'Giám sát tiêm chủng' },
    { path: '/chat', label: 'Trợ lý' },
  ],
  admin: [
    { path: '/overview', label: 'Tổng quan', icon: '▦' },
    { path: '/data-ingestion', label: 'Nạp dữ liệu', icon: '⇩' },
    { path: '/data-processing', label: 'Xử lý dữ liệu', icon: '▤' },
    { path: '/catalog', label: 'Danh mục dữ liệu', icon: '◫' },
    { path: '/data-publishing', label: 'Công bố dữ liệu', icon: '⇧' },
  ],
};

const ADMIN_EXTRA_ACCESS = new Set(['/admin', '/pipeline', '/explore', '/analysis', '/doctor', '/chat']);

// Bác sĩ thấy bản đơn giản: cùng dữ liệu, ẩn tên bảng/view/batch và thuật ngữ kỹ thuật.
const FEATURES: Record<Role, ReadonlySet<Feature>> = {
  doctor: new Set<Feature>(),
  admin: new Set<Feature>(['technicalNames', 'modelMonitoring', 'adminTools']),
};

export function homeFor(role: Role): string {
  return ROLE_ROUTES[role][0].path;
}

export function canAccess(role: Role, path: string): boolean {
  // Bác sĩ vẫn mở được Khám phá / Kết quả phân tích qua liên kết trong trang Giám sát, dù không có trên menu.
  if (role === 'doctor' && (path === '/explore' || path === '/analysis')) return true;
  return ROLE_ROUTES[role].some((r) => r.path === path) || (role === 'admin' && ADMIN_EXTRA_ACCESS.has(path));
}

export function can(role: Role | undefined, feature: Feature): boolean {
  return role !== undefined && FEATURES[role].has(feature);
}

export function useCan(feature: Feature): boolean {
  return can(useAuth().session?.role, feature);
}
