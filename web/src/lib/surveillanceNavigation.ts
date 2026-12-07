import type { ExtraWorkflow } from '../components/explore/ExtraEda';
import type { Workflow } from '../components/explore/EdaComparison';

export type SurveillanceEda = Exclude<Workflow, 'A0'> | Exclude<ExtraWorkflow, 'noise'> | 'UC8';

// Trang bác sĩ chỉ giữ Tổng quan và phần diễn giải hai mô hình (logistic kết cục nghiêm trọng, phân cụm).
// Các EDA khác chỉ còn ở trang EDA quản trị và notebook.

/** Tab "Kết cục nghiêm trọng" chỉ còn mô hình (chấm điểm + giải thích). */
export const OUTCOME_ITEMS: { id: SurveillanceEda; label: string }[] = [
  { id: 'UC8', label: 'Mô hình' },
];

export function activeQuestion(params: URLSearchParams) {
  return OUTCOME_ITEMS.find((item) => item.id === params.get('eda')) ?? OUTCOME_ITEMS[0];
}

/** `eda` có hợp lệ với tab đang mở không (liên kết cũ có thể trỏ tới EDA đã bỏ hoặc sai tab). */
export function edaFits(view: string, eda: string | null) {
  if (!eda) return true;
  if (view === 'analysis') return OUTCOME_ITEMS.some((item) => item.id === eda);
  if (view === 'clusters') return false;
  return true;
}

export function surveillanceAnalysisLocation(search: string, fallback: 'A0' | 'UC8' = 'UC8') {
  const params = new URLSearchParams(search);
  const oldGroup = params.get('group_by');
  const eda = params.get('eda') ?? (oldGroup ? 'A12' : fallback);
  params.delete('eda');
  params.delete('group_by');
  if (eda === 'A0') {
    params.delete('view');
  } else if (eda === 'noise') {
    params.delete('view');
  } else if (eda === 'A1' || eda === 'A11') {
    params.set('view', 'clusters');
  } else {
    params.set('view', 'analysis');
    if (OUTCOME_ITEMS.some((item) => item.id === eda)) params.set('eda', eda);
  }
  params.delete('eda_group');
  return { pathname: '/doctor', search: params.toString() };
}
