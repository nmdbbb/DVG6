import type { components } from '../api/schema';

export const UC8_OUTCOME_LABEL: Record<components['schemas']['UC8FlagCount']['flag'], string> = {
  HOSPITAL: 'Nhập viện',
  X_STAY: 'Kéo dài thời gian nằm viện',
  L_THREAT: 'Đe dọa tính mạng',
  DISABLE: 'Khuyết tật',
  DIED: 'Tử vong',
  BIRTH_DEFECT: 'Dị tật bẩm sinh',
};

export const UC8_REQUEST_STATUS = { requested: 'Chờ xem xét', accepted: 'Đồng ý đánh giá lại', rejected: 'Từ chối' };
