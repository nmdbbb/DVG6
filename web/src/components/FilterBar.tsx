import type { ReactNode } from 'react';
import { useSearchParams } from 'react-router-dom';
import { Combobox, type ComboOption } from './Combobox';

export interface FilterDef {
  param: string;
  label: string;
  options: { value: string; label: string }[];
  kind?: 'select';
}

export interface DateFilterDef {
  param: string;
  label: string;
  kind: 'date';
  min?: string;
  max?: string;
  /** Giá trị hiển thị khi URL chưa có tham số (vd. kỳ mặc định của trang). */
  defaultValue?: string;
  /** Thay cho việc chỉ đặt `param` (vd. đặt cả hai đầu khoảng ngày). */
  onChange?: (value: string | undefined) => void;
}

export interface ComboFilterDef {
  param: string;
  label: string;
  kind: 'combobox';
  fetchOptions: (query: string) => Promise<ComboOption[]>;
  placeholder?: string;
  valueLabel?: (value: string) => string;
}

export type AnyFilterDef = FilterDef | DateFilterDef | ComboFilterDef;

interface Props {
  filters: AnyFilterDef[];
  /** Dính đầu trang khi cuộn. */
  sticky?: boolean;
  /** Có nút "Xóa lọc" khi truyền vào. */
  onClear?: () => void;
  canClear?: boolean;
  children?: ReactNode;
  resetParams?: string[];
}

/** Bộ lọc một hàng phía trên biểu đồ. Trạng thái nằm trên URL để chia sẻ link là thấy đúng view. */
export function FilterBar({ filters, sticky, onClear, canClear, children, resetParams = [] }: Props) {
  const [params, setParams] = useSearchParams();

  function set(param: string, value: string | undefined) {
    setParams(
      (prev) => {
        const next = new URLSearchParams(prev);
        resetParams.forEach((key) => next.delete(key));
        if (value) next.set(param, value);
        else next.delete(param);
        return next;
      },
      { replace: true },
    );
  }

  return (
    <div className={sticky ? 'filter-bar sticky' : 'filter-bar'} role="search" aria-label="Bộ lọc">
      {filters.map((f) => {
        const value = params.get(f.param) ?? '';
        if (f.kind === 'date') {
          return (
            <label key={f.param}>
              <span>{f.label}</span>
              <input
                type="date"
                value={value || f.defaultValue || ''}
                min={f.min}
                max={f.max}
                onChange={(e) => (f.onChange ?? ((v) => set(f.param, v)))(e.target.value || undefined)}
              />
            </label>
          );
        }
        if (f.kind === 'combobox') {
          return (
            <div key={f.param} className="filter-field">
              <span>{f.label}</span>
              <Combobox
                label={f.label}
                value={value || undefined}
                valueLabel={value ? f.valueLabel?.(value) : undefined}
                placeholder={f.placeholder}
                fetchOptions={f.fetchOptions}
                onChange={(v) => set(f.param, v)}
              />
            </div>
          );
        }
        return (
          <label key={f.param}>
            <span>{f.label}</span>
            <select value={value} onChange={(e) => set(f.param, e.target.value || undefined)}>
              {f.options.map((o) => (
                <option key={o.value} value={o.value}>
                  {o.label}
                </option>
              ))}
            </select>
          </label>
        );
      })}
      {children}
      {onClear && (
        <button type="button" className="btn-ghost" onClick={onClear} disabled={!canClear}>
          Xóa lọc
        </button>
      )}
    </div>
  );
}
