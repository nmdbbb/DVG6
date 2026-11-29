import { useEffect, useId, useRef, useState } from 'react';
import { useDebounced } from '../lib/useDebounced';

export interface ComboOption {
  value: string;
  label: string;
}

interface Props {
  label: string;
  value: string | undefined;
  onChange: (value: string | undefined) => void;
  /** Gọi mỗi khi người dùng gõ (đã debounce). Danh sách rất dài (vd. 11 nghìn triệu chứng) nên tìm phía server. */
  fetchOptions: (query: string) => Promise<ComboOption[]>;
  placeholder?: string;
  /** Nhãn hiển thị của giá trị đang chọn (mặc định: chính giá trị). */
  valueLabel?: string;
  /** Hiện nút × bỏ chọn (mặc định có). Tắt khi giá trị chỉ là mặc định, không phải do người dùng chọn. */
  clearable?: boolean;
}

/** Combobox có tìm kiếm (mẫu ARIA 1.2: input role=combobox + listbox). Bàn phím: ↑ ↓ Enter Esc. */
export function Combobox({ label, value, onChange, fetchOptions, placeholder, valueLabel, clearable = true }: Props) {
  const uid = useId();
  const listId = `${uid}-list`;
  const [open, setOpen] = useState(false);
  const [query, setQuery] = useState('');
  const [options, setOptions] = useState<ComboOption[]>([]);
  const [active, setActive] = useState(0);
  const [loading, setLoading] = useState(false);
  const [failed, setFailed] = useState(false);
  const wrap = useRef<HTMLDivElement>(null);
  const fetchRef = useRef(fetchOptions);
  fetchRef.current = fetchOptions;
  const q = useDebounced(query, 250);

  useEffect(() => {
    if (!open) return;
    let alive = true;
    setLoading(true);
    fetchRef
      .current(q)
      .then((o) => {
        if (!alive) return;
        setOptions(o);
        setActive(0);
        setFailed(false);
      })
      .catch(() => alive && (setOptions([]), setFailed(true)))
      .finally(() => alive && setLoading(false));
    return () => {
      alive = false;
    };
  }, [open, q]);

  useEffect(() => {
    if (!open) return;
    const close = (e: MouseEvent) => {
      if (!wrap.current?.contains(e.target as Node)) setOpen(false);
    };
    document.addEventListener('mousedown', close);
    return () => document.removeEventListener('mousedown', close);
  }, [open]);

  function pick(o: ComboOption) {
    onChange(o.value);
    setOpen(false);
    setQuery('');
  }

  function onKeyDown(e: React.KeyboardEvent) {
    if (e.key === 'ArrowDown') {
      e.preventDefault();
      setOpen(true);
      setActive((a) => Math.min(a + 1, options.length - 1));
    } else if (e.key === 'ArrowUp') {
      e.preventDefault();
      setActive((a) => Math.max(a - 1, 0));
    } else if (e.key === 'Enter' && open && options[active]) {
      e.preventDefault();
      pick(options[active]);
    } else if (e.key === 'Escape') {
      setOpen(false);
      setQuery('');
    }
  }

  const shown = open ? query : value ? (valueLabel ?? value) : '';
  return (
    <div className="combobox" ref={wrap}>
      <input
        role="combobox"
        aria-label={label}
        aria-expanded={open}
        aria-controls={listId}
        aria-autocomplete="list"
        aria-activedescendant={open && options[active] ? `${uid}-o${active}` : undefined}
        value={shown}
        placeholder={placeholder}
        title={shown}
        onFocus={() => setOpen(true)}
        onChange={(e) => {
          setQuery(e.target.value);
          setOpen(true);
        }}
        onKeyDown={onKeyDown}
      />
      {value && clearable && (
        <button type="button" className="combobox-clear" aria-label={`Bỏ chọn ${label}`} onClick={() => onChange(undefined)}>
          ×
        </button>
      )}
      {open && (
        <ul id={listId} role="listbox" aria-label={label}>
          {loading && <li className="combobox-note">Đang tải…</li>}
          {!loading && failed && <li className="combobox-note">Không tải được danh sách.</li>}
          {!loading && !failed && options.length === 0 && <li className="combobox-note">Không có kết quả.</li>}
          {options.map((o, i) => (
            <li
              key={o.value}
              id={`${uid}-o${i}`}
              role="option"
              aria-selected={o.value === value}
              className={i === active ? 'active' : undefined}
              onMouseDown={(e) => {
                e.preventDefault();
                pick(o);
              }}
              onMouseEnter={() => setActive(i)}
            >
              {o.label}
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
