/** Biểu tượng ⓘ: định nghĩa hiện khi rê chuột hoặc focus, không chiếm thêm dòng chữ. */
export function Info({ text, label }: { text: string; label?: string }) {
  return <span className="info" tabIndex={0} role="note" title={text} aria-label={label ? `${label}: ${text}` : text}>ⓘ</span>;
}
