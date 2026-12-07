// Nhãn và định dạng cho trang vận hành (/admin).
import { fmtDec } from './analysisLabels';
import { fmtInt } from './format';

export const MODE_LABEL: Record<string, string> = { live: 'Nguồn thật (live)', mock: 'Mock (phát lại)' };

export const STATUS_LABEL: Record<string, string> = {
  success: 'Thành công',
  failed: 'Thất bại',
  running: 'Đang chạy',
};

export const shortId = (id: string | null | undefined): string => (id ? id.slice(0, 8) : '—');

/** +1.234 / −1.234 (dấu trừ thật), 0 không dấu. */
export function fmtSigned(n: number): string {
  if (n === 0) return '0';
  return `${n > 0 ? '+' : '−'}${fmtInt(Math.abs(n))}`;
}

export function fmtDeltaPct(p: number | null | undefined): string {
  if (p == null) return 'không xác định (kỳ trước bằng 0)';
  return `${p > 0 ? '+' : p < 0 ? '−' : ''}${fmtDec(Math.abs(p), 1)}%`;
}

/** Số báo cáo kỳ trước -> kỳ này của một phần, ví dụ "1.200 → 900". */
export const fmtFromTo = (prev: number | null, cur: number | null): string =>
  prev == null || cur == null ? '—' : `${fmtInt(prev)} → ${fmtInt(cur)}`;

export const PIPELINE_COMMANDS: { cmd: string; note: string }[] = [
  { cmd: 'make ingest', note: 'nạp lại dữ liệu từ các nguồn (kiểm checksum file tải tay trước)' },
  { cmd: 'make transform', note: 'dựng lại staging, core, analytics bằng dbt' },
  { cmd: 'make quality', note: 'chạy kiểm tra chất lượng; có check error không đạt thì pipeline dừng' },
  { cmd: 'make load-analysis', note: 'nạp kết quả phân tích A3/A5 và mô hình vào analytics' },
  { cmd: 'make publish', note: 'đẩy core + analytics + meta lên kho dùng chung (chỉ khi dùng Neon)' },
];
