import { createContext, useContext } from 'react';
import type { ApiResponse } from '../../api/client';
import type { CardState } from '../ChartCard';
import type { SharedQuery } from '../../lib/exploreFilters';
import { type ApiState, useApi } from '../../lib/useApi';

/** Bộ lọc đã debounce + kỳ hiệu lực (recv_from/recv_to tường minh) mà MỌI card phải dùng. */
export type PageQuery = SharedQuery & { recv_from: string; recv_to: string };

export interface ExploreCtx {
  /** undefined khi chưa biết kỳ hiệu lực (đang tải /explore/period) hoặc chưa có dữ liệu. */
  q: PageQuery | undefined;
  /** Kỳ hiệu lực đã biết nhưng không có dữ liệu nào trong kho. */
  noData: boolean;
  applied: SharedQuery;
  params: URLSearchParams;
  setParam: (key: string, value: string | undefined) => void;
  period: ApiState<ApiResponse<'/explore/period'>>;
  trend: ApiState<ApiResponse<'/explore/trend'>>;
  summary: ApiState<ApiResponse<'/explore/summary'>>;
}

/** Mảng rỗng dùng chung: `?? []` tạo mảng mới mỗi lần render làm useMemo/option của biểu đồ đổi liên tục. */
export const EMPTY: never[] = [];

export const ExploreContext = createContext<ExploreCtx | undefined>(undefined);

export function useExplore(): ExploreCtx {
  const v = useContext(ExploreContext);
  if (!v) throw new Error('useExplore phải nằm trong ExploreContext');
  return v;
}

/** Gọi API với kỳ + bộ lọc của trang; tự gọi lại khi chúng đổi. `extraKey` chứa tham số riêng của card. */
export function useExploreApi<T>(fetcher: (q: PageQuery) => Promise<T>, extraKey: string): ApiState<T> {
  const { q } = useExplore();
  return useApi<T>(() => (q ? fetcher(q) : (Promise.resolve(undefined) as Promise<T>)), JSON.stringify([extraKey, q]));
}

/** Gộp trạng thái fetch thành trạng thái hiển thị của ChartCard. */
export function toCardState(
  s: { loading: boolean; error: string | undefined },
  ctx: Pick<ExploreCtx, 'q' | 'noData' | 'period'>,
  empty: boolean,
): CardState {
  const error = s.error ?? ctx.period.error;
  return {
    loading: s.loading || (!ctx.q && !ctx.noData && !error),
    error,
    empty: ctx.noData || empty,
  };
}
