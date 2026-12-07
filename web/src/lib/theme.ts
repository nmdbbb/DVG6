// Màu biểu đồ đọc từ CSS custom property (styles.css), nên sáng/tối đổi ở một chỗ.
export function cssVar(name: string): string {
  return getComputedStyle(document.documentElement).getPropertyValue(name).trim();
}

export function chartTokens() {
  return {
    series1: cssVar('--series-1'),
    series2: cssVar('--series-2'),
    series3: cssVar('--series-3'),
    good: cssVar('--status-good'),
    warning: cssVar('--status-warning'),
    critical: cssVar('--status-critical'),
    text: cssVar('--text-primary'),
    textSecondary: cssVar('--text-secondary'),
    muted: cssVar('--text-muted'),
    grid: cssVar('--grid'),
    axis: cssVar('--axis'),
    surface: cssVar('--surface-1'),
    increase: cssVar('--delta-up'),
    decrease: cssVar('--delta-down'),
  };
}

function luminance(hex: string): number | undefined {
  const m = /^#([0-9a-f]{6})$/i.exec(hex.trim());
  if (!m) return undefined;
  const [r, g, b] = [0, 2, 4].map((i) => {
    const v = parseInt(m[1].slice(i, i + 2), 16) / 255;
    return v <= 0.03928 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4;
  });
  return 0.2126 * r + 0.7152 * g + 0.0722 * b;
}

/** Trộn hai màu #rrggbb theo tỉ lệ t (0 = a, 1 = b). */
export function mixHex(a: string, b: string, t: number): string {
  const ch = (h: string, i: number) => parseInt(h.slice(i, i + 2), 16);
  const out = [1, 3, 5].map((i) => Math.round(ch(a, i) * (1 - t) + ch(b, i) * t).toString(16).padStart(2, '0'));
  return `#${out.join('')}`;
}

/** Chữ trắng hoặc đen, chọn màu có tương phản cao hơn với nền `bg` (#rrggbb); dùng cho nhãn đặt trên thanh/ô màu. */
export function readableInk(bg: string): string {
  const l = luminance(bg);
  if (l === undefined) return '#111111';
  const whiteContrast = 1.05 / (l + 0.05);
  const blackContrast = (l + 0.05) / (0.0056 + 0.05); // #111111 có độ sáng ≈ 0.0056
  return whiteContrast > blackContrast ? '#ffffff' : '#111111';
}
