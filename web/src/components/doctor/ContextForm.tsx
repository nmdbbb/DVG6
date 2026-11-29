import { useEffect, useState } from 'react';
import { apiGet } from '../../api/client';
import type { DoctorQuery } from '../../lib/doctorParams';
import { valueLabel } from '../../lib/exploreLabels';
import { fmtInt } from '../../lib/format';
import { SYMPTOM_VI_REVIEWED, searchSymptomVi, symptomLabel } from '../../lib/symptom_vi';
import { useApi } from '../../lib/useApi';
import { Combobox, type ComboOption } from '../Combobox';

type Dim = 'manufacturer' | 'age_group' | 'sex';

function ContextSelect({
  dim,
  label,
  all,
  value,
  onChange,
}: {
  dim: Dim;
  label: string;
  all: string;
  value: string | undefined;
  onChange: (v: string | undefined) => void;
}) {
  const res = useApi(() => apiGet('/dimensions/{dim}', { path: { dim }, query: { limit: 200 } }), `doctor:dim:${dim}`);
  return (
    <label className="doctor-field">
      <span>{label}</span>
      <select value={value ?? ''} onChange={(e) => onChange(e.target.value || undefined)}>
        <option value="">{all}</option>
        {(res.data?.data ?? []).map((r) => (
          <option key={r.value} value={r.value}>
            {valueLabel(dim, r.value)} ({fmtInt(r.n_reports)})
          </option>
        ))}
      </select>
    </label>
  );
}

/** Gợi ý triệu chứng: tìm theo tên tiếng Anh ở server; nhãn tiếng Việt khớp thì được đưa lên đầu. */
async function symptomOptions(q: string): Promise<ComboOption[]> {
  const res = await apiGet('/dimensions/{dim}', { path: { dim: 'symptom' }, query: { q: q || undefined, limit: 30 } });
  const fromServer = res.data.map((r) => ({ value: r.value, label: `${symptomLabel(r.value)} (${fmtInt(r.n_reports)})` }));
  const vi = searchSymptomVi(q)
    .filter((name) => !fromServer.some((o) => o.value === name))
    .map((name) => ({ value: name, label: symptomLabel(name) }));
  return [...vi, ...fromServer];
}

interface Props {
  applied: DoctorQuery;
  onApply: (q: DoctorQuery) => void;
  /** Dòng "Dựa trên n báo cáo …" khi đã có kết quả. */
  basis?: string;
}

export function ContextForm({ applied, onApply, basis }: Props) {
  const [draft, setDraft] = useState<DoctorQuery>(applied);
  // Mở lại link hoặc bấm nút chọn nhanh: đồng bộ ô nhập theo URL.
  useEffect(() => setDraft(applied), [applied.symptom, applied.manufacturer, applied.age_group, applied.sex]); // eslint-disable-line react-hooks/exhaustive-deps
  const patch = (p: Partial<DoctorQuery>) => setDraft((d) => ({ ...d, ...p }));

  return (
    <form
      className="doctor-form card"
      onSubmit={(e) => {
        e.preventDefault();
        if (draft.symptom) onApply(draft);
      }}
    >
      <div className="doctor-field doctor-field-wide">
        <span id="doctor-symptom-label">Triệu chứng sau tiêm</span>
        <Combobox
          label="Triệu chứng sau tiêm"
          value={draft.symptom}
          valueLabel={draft.symptom ? symptomLabel(draft.symptom) : undefined}
          placeholder="Gõ tên triệu chứng (tiếng Anh hoặc tiếng Việt)…"
          fetchOptions={symptomOptions}
          onChange={(v) => patch({ symptom: v })}
        />
        {!SYMPTOM_VI_REVIEWED && (
          <small className="muted">Tên tiếng Việt chưa được bác sĩ rà soát; tên MedDRA tiếng Anh là tên chuẩn.</small>
        )}
      </div>
      <ContextSelect
        dim="manufacturer"
        label="Vắc xin đã tiêm"
        all="Mọi vắc xin"
        value={draft.manufacturer}
        onChange={(v) => patch({ manufacturer: v })}
      />
      <ContextSelect dim="age_group" label="Nhóm tuổi" all="Mọi nhóm tuổi" value={draft.age_group} onChange={(v) => patch({ age_group: v })} />
      <ContextSelect dim="sex" label="Giới tính" all="Mọi giới tính" value={draft.sex} onChange={(v) => patch({ sex: v })} />
      <button type="submit" className="btn-primary" disabled={!draft.symptom}>
        Xem kết quả
      </button>
      <div className="doctor-basis">
        {basis && <p>{basis}</p>}
        <p className="muted">
          Không lưu thông tin người bệnh. Trang chỉ gửi triệu chứng, vắc xin, nhóm tuổi và giới để tra cứu số liệu tổng hợp.
        </p>
      </div>
    </form>
  );
}
