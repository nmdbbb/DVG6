// Trạng thái bộ lọc của trang Khám phá. Nằm trên query string để chia sẻ link là thấy đúng view.
import { useCallback, useMemo } from 'react';
import { useSearchParams } from 'react-router-dom';
import { useDebounced } from './useDebounced';

export const OUTCOMES = ['hospitalized', 'er_visit', 'life_threatening', 'disability', 'death'] as const;
export type Outcome = (typeof OUTCOMES)[number];

export const FILTER_KEYS = [
  'recv_from',
  'recv_to',
  'manufacturer',
  'product',
  'age_group',
  'sex',
  'symptom',
  'outcome',
  'vaccine_type',
  'dose_series',
  'lot',
  'state_code',
  'severity',
  'recovery',
  'exclude_product',
] as const;
export type FilterKey = (typeof FILTER_KEYS)[number];

/** Tham số riêng của từng card (không phải bộ lọc chung). */
export const LOCAL_KEYS = ['a9s', 'a12s', 'a12x', 'a12y', 'a11m', 'eda_group'] as const;

/** Số hàng đầu mà trang yêu cầu. PHẢI khớp DEFAULT_TOP_N trong api/warmup.py để request mặc định trúng cache warm-up. */
export const TOP_N = 10;
export const A12_DEFAULT = { x: 'age_group', y: 'sex' } as const;

export interface SharedQuery {
  recv_from?: string;
  recv_to?: string;
  manufacturer?: string;
  product?: string;
  age_group?: string;
  sex?: string;
  symptom?: string;
  outcome?: Outcome;
  vaccine_type?: string;
  dose_series?: string;
  lot?: string;
  state_code?: string;
  severity?: 'serious' | 'other';
  recovery?: 'Y' | 'N' | 'UNKNOWN';
  exclude_product?: string;
}

function read(params: URLSearchParams): SharedQuery {
  const q: Record<string, string> = {};
  for (const k of FILTER_KEYS) {
    const v = params.get(k);
    if (v) q[k] = v;
  }
  if (q.outcome && !(OUTCOMES as readonly string[]).includes(q.outcome)) delete q.outcome;
  if (q.product) delete q.exclude_product;
  if (q.severity && !['serious', 'other'].includes(q.severity)) delete q.severity;
  if (q.recovery && !['Y', 'N', 'UNKNOWN'].includes(q.recovery)) delete q.recovery;
  return q as SharedQuery;
}

export function useExploreFilters() {
  const [params, setParams] = useSearchParams();
  const filters = useMemo(() => read(params), [params]);

  // Chuỗi ổn định để debounce; cards chỉ fetch theo bản đã debounce (~300 ms).
  const serialized = JSON.stringify(filters);
  const settled = useDebounced(serialized, 300);
  const applied = useMemo(() => JSON.parse(settled) as SharedQuery, [settled]);

  const setParam = useCallback(
    (key: string, value: string | undefined) => {
      setParams(
        (prev) => {
          const next = new URLSearchParams(prev);
          if (value) next.set(key, value);
          else next.delete(key);
          return next;
        },
        { replace: true },
      );
    },
    [setParams],
  );

  /** Đổi nhiều tham số cùng lúc (một lần cập nhật URL): vd. đặt cả recv_from và recv_to. */
  const setMany = useCallback(
    (entries: Record<string, string | undefined>) => {
      setParams(
        (prev) => {
          const next = new URLSearchParams(prev);
          for (const [k, v] of Object.entries(entries)) {
            if (v) next.set(k, v);
            else next.delete(k);
          }
          return next;
        },
        { replace: true },
      );
    },
    [setParams],
  );

  const clear = useCallback(() => {
    setParams(
      (prev) => {
        const next = new URLSearchParams(prev);
        [...FILTER_KEYS, ...LOCAL_KEYS].forEach((k) => next.delete(k));
        return next;
      },
      { replace: true },
    );
  }, [setParams]);

  const hasAny = FILTER_KEYS.some((k) => params.has(k)) || LOCAL_KEYS.some((k) => params.has(k));
  return { params, filters, applied, pending: serialized !== settled, setParam, setMany, clear, hasAny };
}
