// Nhãn tiếng Việt và định dạng cho trang Kết quả phân tích.

const VAR_LABEL: Record<string, string> = {
  manufacturer: 'Hãng vắc-xin',
  'report year': 'Năm báo cáo',
  'age group': 'Nhóm tuổi',
  gender: 'Giới tính',
  'symptom profile': 'Hồ sơ triệu chứng',
};

export const varLabel = (v: string): string => VAR_LABEL[v] ?? v;

export const METRIC_LABEL: Record<string, string> = {
  pr_auc: 'PR-AUC',
  roc_auc: 'ROC-AUC',
  f1: 'F1',
  brier: 'Brier score',
};

/** Thang Cramér's V của thanh hiển thị (nêu trong tiêu đề phụ của card). */
export const V_SCALE_MAX = 0.3;

const dec = (digits: number) => new Intl.NumberFormat('vi-VN', { maximumFractionDigits: digits, minimumFractionDigits: digits });
const fmts = new Map<number, Intl.NumberFormat>();

export function fmtDec(v: number | null | undefined, digits = 2): string {
  if (v == null) return '—';
  let f = fmts.get(digits);
  if (!f) {
    f = dec(digits);
    fmts.set(digits, f);
  }
  return f.format(v);
}

export function fmtP(p: number): string {
  return p < 0.001 ? '< 0,001' : fmtDec(p, 3);
}

/** Tỷ lệ 0-1 thành phần trăm. */
export const fmtShare = (v: number, digits = 2): string => `${fmtDec(v * 100, digits)}%`;
