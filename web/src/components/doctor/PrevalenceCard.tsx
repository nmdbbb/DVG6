import { BY_VALUES, type By } from '../../lib/doctorParams';
import { DIM_LABEL, valueLabel } from '../../lib/exploreLabels';
import { fmtInt } from '../../lib/format';
import { ChartCard } from '../ChartCard';
import { cardState, HBar, NoReports, pct, type ProfileRes, SMALL_SAMPLE_WARNING, Skeleton } from './shared';

const BY_LABEL: Record<By, string> = {
  manufacturer: 'Vắc xin',
  age_group: 'Độ tuổi',
  sex: 'Giới tính',
  report_year: 'Năm',
};

interface Props {
  res: ProfileRes;
  by: By;
  onBy: (by: By) => void;
  multiYear: boolean;
}

export function PrevalenceCard({ res, by, onBy, multiYear }: Props) {
  const d = res.data?.data;
  const options = BY_VALUES.filter((v) => v !== 'report_year' || multiYear);
  const rows = d?.prevalence ?? [];
  const max = Math.max(0, ...rows.map((r) => r.pct ?? 0));
  const toggle = (
    <div className="seg" role="group" aria-label="Nhóm so sánh">
      {options.map((v) => (
        <button key={v} type="button" aria-pressed={by === v} className={by === v ? 'on' : undefined} onClick={() => onBy(v)}>
          {BY_LABEL[v]}
        </button>
      ))}
    </div>
  );
  return (
    <ChartCard
      title="Mức độ phổ biến theo nhóm"
      subtitle={
        d
          ? `Trong mỗi nhóm ${DIM_LABEL[by === 'manufacturer' ? 'manufacturer' : by].toLowerCase()}, % báo cáo có triệu chứng này. Mẫu số mỗi dòng: số báo cáo của nhóm đó (n).`
          : 'Trong mỗi nhóm, % báo cáo có triệu chứng này.'
      }
      n={d ? `${fmtInt(d.context_reports)} báo cáo theo bối cảnh` : undefined}
      meta={res.data?.meta}
      state={cardState(res)}
      controls={toggle}
      warnings={[d?.small_sample && SMALL_SAMPLE_WARNING]}
      notes={[
        'Để so sánh các nhóm, bộ lọc cùng chiều với nhóm đang xem được bỏ qua; hai bộ lọc còn lại vẫn áp dụng.',
        by === 'manufacturer' && 'Một báo cáo ghi nhiều loại vắc xin được tính ở từng loại, nên các nhóm có thể cộng lại lớn hơn tổng.',
        'Chênh lệch giữa các nhóm là chênh lệch số báo cáo, không phải chênh lệch nguy cơ.',
      ]}
    >
      {!d ? (
        <Skeleton />
      ) : d.n === 0 && rows.every((r) => r.symptom_reports === 0) ? (
        <NoReports />
      ) : (
        <ul className="hbars">
          {rows.map((r) => (
            <HBar
              key={r.group}
              label={valueLabel(by, r.group)}
              value={max > 0 && r.pct != null ? (r.pct / max) * 100 : 0}
              caption={
                <>
                  {pct(r.pct)} · n = {fmtInt(r.group_reports)}
                  {r.group_reports < d.small_sample_threshold && <span className="muted"> (ít báo cáo)</span>}
                </>
              }
            />
          ))}
        </ul>
      )}
    </ChartCard>
  );
}
