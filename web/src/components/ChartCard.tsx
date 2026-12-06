import type { ReactNode } from 'react';
import type { ResponseMeta } from '../api/client';
import { downloadCsv } from '../lib/csv';
import { fmtAsOf, fmtInt } from '../lib/format';
import { useCan } from '../lib/permissions';

export interface CardState {
  loading?: boolean;
  error?: string;
  /** Có phản hồi nhưng không có dòng nào để vẽ. */
  empty?: boolean;
}

interface Props {
  title: string;
  meta?: ResponseMeta;
  rows?: object[];
  csvName?: string;
  children: ReactNode;
  /** Mẫu số của biểu đồ, một câu. */
  subtitle?: ReactNode;
  /** n của biểu đồ (số báo cáo/mẫu); hiện ở chân card cùng as_of. */
  n?: ReactNode;
  /** Chú thích giải thích (màu muted): cách đọc biểu đồ, bộ lọc đang áp... */
  notes?: ReactNode[];
  /** Cảnh báo thật (màu cam, có dấu !): tháng chưa đủ, dữ liệu thiếu, phần giải thích chưa đầy đủ. */
  warnings?: ReactNode[];
  state?: CardState;
  /** Điều khiển riêng của card (dropdown...), đặt dưới tiêu đề. */
  controls?: ReactNode;
  compact?: boolean;
}

/**
 * Khung chung cho mọi biểu đồ/bảng: tiêu đề, mẫu số, trạng thái loading/lỗi/rỗng riêng, nút tải CSV,
 * chân card có n và as_of. Tên nguồn (mart/bảng) chỉ hiện với vai trò có quyền technicalNames.
 */
export function ChartCard({ title, meta, rows, csvName, children, subtitle, n, notes, warnings, state, controls, compact = false }: Props) {
  const technical = useCan('technicalNames');
  const showBody = !state?.error && !(state?.empty && !state.loading);
  return (
    <section className="card" aria-busy={state?.loading || undefined}>
      <header className="card-head">
        <div>
          <h2>{title}</h2>
          {subtitle && <p className="card-sub">{subtitle}</p>}
          {!subtitle && meta && (
            <p className="provenance">
              Cập nhật lúc {fmtAsOf(meta.as_of)}
              {technical && (
                <>
                  {' '}
                  · nguồn <code>{meta.source}</code>
                </>
              )}{' '}
              · {meta.row_count} dòng
            </p>
          )}
        </div>
        {rows && csvName && (
          <button className="btn-ghost" onClick={() => downloadCsv(csvName, rows)} disabled={!rows.length}>
            Tải CSV
          </button>
        )}
      </header>
      {controls && <div className="card-controls">{controls}</div>}
      {state?.error && (
        <p className="error" role="alert">
          Không tải được biểu đồ này: {state.error}
        </p>
      )}
      {state?.loading && !state.error && !showBody && <div className="skeleton" aria-label="Đang tải" />}
      {state?.empty && !state.loading && !state.error && (
        <p className="muted card-empty">Không có báo cáo nào khớp bộ lọc và kỳ đang chọn.</p>
      )}
      {showBody && <div className={state?.loading ? 'card-body is-loading' : 'card-body'}>{children}</div>}
      {warnings?.filter(Boolean).map((t, i) => (
        <p key={`w${i}`} className="card-note warn" role="note">
          {t}
        </p>
      ))}
      {compact && notes?.some(Boolean) ? <details className="eda-details eda-method">
        <summary>Cách đọc biểu đồ</summary>
        {notes.filter(Boolean).map((note, index) => <p className="card-note" key={index}>{note}</p>)}
      </details> : notes?.filter(Boolean).map((note, index) => <p className="card-note" key={index}>{note}</p>)}
      {!compact && (n != null || (subtitle && meta)) && (
        <footer className="card-foot">
          {n != null && <span>n = {typeof n === 'number' ? fmtInt(n) : n}</span>}
          {meta && subtitle && (
            <span>
              Cập nhật lúc {fmtAsOf(meta.as_of)}
              {technical && (
                <>
                  {' '}
                  · nguồn <code>{meta.source}</code>
                </>
              )}
            </span>
          )}
          <span>Số báo cáo VAERS, không phải tỷ lệ mắc hay bằng chứng nhân quả.</span>
        </footer>
      )}
    </section>
  );
}
