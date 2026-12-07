// Trạng thái luôn đi kèm biểu tượng + chữ, không bao giờ chỉ dựa vào màu.
type Kind = 'pass' | 'warning' | 'error' | 'running' | 'success' | 'failed';

const LOOK: Record<Kind, { icon: string; label: string; tone: string }> = {
  pass: { icon: '✓', label: 'Đạt', tone: 'good' },
  success: { icon: '✓', label: 'Thành công', tone: 'good' },
  warning: { icon: '!', label: 'Cảnh báo', tone: 'warning' },
  error: { icon: '✕', label: 'Lỗi', tone: 'critical' },
  failed: { icon: '✕', label: 'Thất bại', tone: 'critical' },
  running: { icon: '…', label: 'Đang chạy', tone: 'neutral' },
};

export function QualityBadge({ kind }: { kind: Kind }) {
  const look = LOOK[kind];
  return (
    <span className={`badge badge-${look.tone}`}>
      <span aria-hidden="true">{look.icon}</span> {look.label}
    </span>
  );
}

export function checkKind(passed: boolean, severity: string): Kind {
  if (passed) return 'pass';
  return severity === 'error' ? 'error' : 'warning';
}

export type Tone = 'good' | 'warning' | 'critical' | 'neutral';
const TONE_ICON: Record<Tone, string> = { good: '✓', warning: '!', critical: '✕', neutral: '•' };

/** Huy hiệu có chữ tùy ý (tiếng Việt) và biểu tượng theo mức: trạng thái không bao giờ chỉ dựa vào màu. */
export function StatusBadge({ tone, children }: { tone: Tone; children: string }) {
  return (
    <span className={`badge badge-${tone}`}>
      <span aria-hidden="true">{TONE_ICON[tone]}</span> {children}
    </span>
  );
}
