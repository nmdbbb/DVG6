import type { ExtraWorkflow } from '../components/explore/ExtraEda';
import type { Workflow } from '../components/explore/EdaComparison';

export type SurveillanceEda = Exclude<Workflow, 'A0'> | Exclude<ExtraWorkflow, 'noise'>;

export const QUESTIONS: { label: string; items: { id: SurveillanceEda; label: string }[] }[] = [
  { label: 'Biến cố thay đổi thế nào?', items: [
    { id: 'A1', label: 'Biến cố nào tăng hoặc giảm?' },
    { id: 'A9', label: 'Khởi phát sau tiêm bao lâu?' },
    { id: 'A10', label: 'Ghi nhận những kết cục nào?' },
  ] },
  { label: 'Thay đổi tập trung ở nhóm nào?', items: [
    { id: 'A12', label: 'Tỷ trọng theo nhóm, sản phẩm hoặc hãng' },
    { id: 'A2', label: 'Tỷ trọng theo tuổi × giới' },
    { id: 'A8', label: 'Phân bố độ tuổi' },
    { id: 'A7', label: 'Dị ứng và biến cố đồng ghi nhận' },
  ] },
  { label: 'Triệu chứng nào thường được ghi cùng?', items: [
    { id: 'A11', label: 'Cặp triệu chứng đồng báo cáo' },
    { id: 'A5', label: 'Luật kết hợp nhiều triệu chứng' },
  ] },
  { label: 'Phân tích chuyên sâu', items: [
    { id: 'A3', label: 'Liên hệ thống kê' },
    { id: 'A4', label: 'Cụm triệu chứng theo tuổi' },
    { id: 'A6', label: 'Bản đồ kiểu báo cáo SOM' },
  ] },
];

const workflows = QUESTIONS.flatMap((group) => group.items);
export function activeQuestion(params: URLSearchParams) {
  return workflows.find((item) => item.id === params.get('eda')) ?? workflows[0];
}

export function surveillanceAnalysisLocation(search: string, fallback: 'A0' | 'A1' = 'A1') {
  const params = new URLSearchParams(search);
  const oldGroup = params.get('group_by');
  const eda = params.get('eda') ?? (oldGroup ? 'A12' : fallback);
  params.set('eda', eda);
  if (eda === 'A0') {
    params.delete('view');
    params.delete('eda');
    params.set('overview_details', '1');
  } else if (eda === 'noise') {
    params.set('view', 'signals');
    params.set('signal_mode', 'noise');
    params.delete('eda');
  } else {
    params.set('view', 'analysis');
    if (eda === 'A12' && oldGroup && ['age_group', 'sex', 'manufacturer', 'product', 'dose_series'].includes(oldGroup)) {
      if (!params.has('eda_group')) params.set('eda_group', oldGroup);
      params.delete('group_by');
    }
  }
  return { pathname: '/doctor', search: params.toString() };
}
