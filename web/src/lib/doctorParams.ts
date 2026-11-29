import { useCallback } from 'react';
import { useSearchParams } from 'react-router-dom';

export const BY_VALUES = ['manufacturer', 'age_group', 'sex', 'report_year'] as const;
export type By = (typeof BY_VALUES)[number];

export interface DoctorQuery {
  symptom?: string;
  manufacturer?: string;
  age_group?: string;
  sex?: string;
}

/**
 * Trạng thái trang bác sĩ nằm trên URL (symptom, manufacturer, age_group, sex, by) để mở lại đúng kết quả.
 * Chỉ các tham số này được gửi lên API; không có gì khác (không cookie phiên bệnh nhân, không localStorage).
 */
export function useDoctorParams() {
  const [params, setParams] = useSearchParams();
  const applied: DoctorQuery = {
    symptom: params.get('symptom') || undefined,
    manufacturer: params.get('manufacturer') || undefined,
    age_group: params.get('age_group') || undefined,
    sex: params.get('sex') || undefined,
  };
  const rawBy = params.get('by');
  const by: By = (BY_VALUES as readonly string[]).includes(rawBy ?? '') ? (rawBy as By) : 'manufacturer';

  /** "Xem kết quả": ghi cả bộ lựa chọn lên URL; giữ nguyên chiều `by` đang xem. */
  const apply = useCallback(
    (q: DoctorQuery) =>
      setParams((p) => {
        const next = new URLSearchParams();
        for (const [k, v] of Object.entries(q)) if (v) next.set(k, v);
        const keepBy = p.get('by');
        if (keepBy) next.set('by', keepBy);
        return next;
      }),
    [setParams],
  );

  const setBy = useCallback(
    (value: By) =>
      setParams(
        (p) => {
          const next = new URLSearchParams(p);
          if (value === 'manufacturer') next.delete('by');
          else next.set('by', value);
          return next;
        },
        { replace: true },
      ),
    [setParams],
  );

  return { applied, by, apply, setBy };
}
