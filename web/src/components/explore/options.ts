import { apiGet } from '../../api/client';
import type { ComboOption } from '../Combobox';
import { valueLabel } from '../../lib/exploreLabels';
import { fmtInt } from '../../lib/format';

export type DimName = 'manufacturer' | 'product' | 'age_group' | 'sex' | 'symptom' | 'report_year' | 'outcome';

/** Hàm lấy lựa chọn cho Combobox từ /dimensions/{dim} (tìm phía server: triệu chứng có hàng nghìn giá trị). */
export function dimensionOptions(dim: DimName, limit = 50) {
  return async (q: string): Promise<ComboOption[]> => {
    const res = await apiGet('/dimensions/{dim}', { path: { dim }, query: { q: q || undefined, limit } });
    return res.data.map((r) => ({ value: r.value, label: `${dim === 'outcome' ? r.label : valueLabel(dim, r.value)} (${fmtInt(r.n_reports)})` }));
  };
}
