import { useEffect, useState } from 'react';

/** Giá trị trễ `ms` mili giây sau lần đổi cuối: dùng làm khóa fetch để gõ/chọn liên tục không bắn request liên tục. */
export function useDebounced<T>(value: T, ms = 300): T {
  const [v, setV] = useState(value);
  useEffect(() => {
    const t = window.setTimeout(() => setV(value), ms);
    return () => window.clearTimeout(t);
  }, [value, ms]);
  return v;
}
