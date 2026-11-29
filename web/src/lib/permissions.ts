// Nguồn duy nhất cho route và menu theo vai trò. Thêm trang mới: chỉ sửa file này.
import type { Role } from '../api/client';
import { useAuth } from './auth';

export type Feature = 'technicalNames' | 'modelMonitoring' | 'adminTools';

export interface RouteDef {
  path: string;
  label: string;
}

export const ROLE_LABEL: Record<Role, string> = {
  doctor: 'Bác sĩ',
  admin: 'Quản trị dữ liệu',
};

export const ROLE_ROUTES: Record<Role, RouteDef[]> = {
  doctor: [
    { path: '/doctor', label: 'Tra cứu triệu chứng' },
    { path: '/explore', label: 'Khám phá' },
    { path: '/analysis', label: 'Kết quả phân tích' },
    { path: '/chat', label: 'Trợ lý' },
  ],
  admin: [
    { path: '/admin', label: 'Trung tâm vận hành' },
    { path: '/overview', label: 'Tổng quan warehouse' },
    { path: '/pipeline', label: 'Sức khỏe pipeline' },
    { path: '/catalog', label: 'Catalog' },
    { path: '/explore', label: 'Khám phá' },
    { path: '/analysis', label: 'Phân tích & mô hình' },
    { path: '/doctor', label: 'Xem như bác sĩ' },
    { path: '/chat', label: 'Trợ lý' },
  ],
};

// Bác sĩ thấy bản đơn giản: cùng dữ liệu, ẩn tên bảng/view/batch và thuật ngữ kỹ thuật.
const FEATURES: Record<Role, ReadonlySet<Feature>> = {
  doctor: new Set<Feature>(),
  admin: new Set<Feature>(['technicalNames', 'modelMonitoring', 'adminTools']),
};

export function homeFor(role: Role): string {
  return ROLE_ROUTES[role][0].path;
}

export function canAccess(role: Role, path: string): boolean {
  return ROLE_ROUTES[role].some((r) => r.path === path);
}

export function can(role: Role | undefined, feature: Feature): boolean {
  return role !== undefined && FEATURES[role].has(feature);
}

export function useCan(feature: Feature): boolean {
  return can(useAuth().session?.role, feature);
}
