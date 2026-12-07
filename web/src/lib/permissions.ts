// Nguồn duy nhất cho route và menu theo vai trò. Thêm trang mới: chỉ sửa file này.
import type { Role } from '../api/client';
import { useAuth } from './auth';

export type Feature = 'technicalNames' | 'modelMonitoring' | 'adminTools';

export interface RouteDef {
  path: string;
  label: string;
  icon?: string;
  /** Mục lớn trên menu (route liền nhau cùng group hiện dưới một tiêu đề). */
  group?: string;
}

const DATA = 'Nạp và Xử lý dữ liệu';
const MODELS = 'Mô hình hỗ trợ';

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
    { path: '/overview', label: 'Tổng quan', icon: '▦', group: DATA },
    { path: '/data-ingestion', label: 'Nạp dữ liệu', icon: '⇩', group: DATA },
    { path: '/data-processing', label: 'Xử lý dữ liệu', icon: '▤', group: DATA },
    { path: '/eda', label: 'Tổng quan dữ liệu', icon: '◔', group: DATA },
    { path: '/catalog', label: 'Danh mục dữ liệu', icon: '◫', group: DATA },
    { path: '/data-publishing', label: 'Công bố dữ liệu', icon: '⇧', group: DATA },
    { path: '/models/eda', label: 'EDA mô hình', icon: '◭', group: MODELS },
    { path: '/models/train', label: 'Train lại', icon: '↻', group: MODELS },
    { path: '/models/publish', label: 'Công bố mô hình', icon: '⇪', group: MODELS },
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
