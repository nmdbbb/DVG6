import { fmtDec } from '../../lib/analysisLabels';
import { fmtInt } from '../../lib/format';
import { symptomLabel } from '../../lib/symptom_vi';
import { ChartCard } from '../ChartCard';
import { cardState, HBar, NoReports, pct, type ProfileRes, SMALL_SAMPLE_WARNING, Skeleton } from './shared';

export function CoReportedCard({ res }: { res: ProfileRes }) {
  const d = res.data?.data;
  return (
    <ChartCard
      title="Hay được báo cáo cùng"
      subtitle={
        d
          ? `Năm triệu chứng khác xuất hiện cùng nhiều nhất trong ${fmtInt(d.n)} báo cáo có triệu chứng này. “Gấp … lần” là lift: so với mức kỳ vọng nếu hai triệu chứng độc lập, tính trên ${fmtInt(d.context_reports)} báo cáo theo bối cảnh.`
          : 'Các triệu chứng khác hay xuất hiện cùng trong một báo cáo.'
      }
      n={d?.n}
      meta={res.data?.meta}
      state={cardState(res)}
      warnings={[d?.small_sample && SMALL_SAMPLE_WARNING]}
      notes={['Lift lớn hơn 1: hai triệu chứng cùng được nêu nhiều hơn kỳ vọng; không phải quan hệ nhân quả.']}
    >
      {!d ? (
        <Skeleton />
      ) : d.co_reported.length === 0 ? (
        <NoReports>Không có triệu chứng nào khác được báo cáo cùng.</NoReports>
      ) : (
        <ul className="hbars">
          {d.co_reported.map((c) => (
            <HBar
              key={c.symptom}
              label={symptomLabel(c.symptom)}
              value={c.pct}
              caption={`${pct(c.pct)} báo cáo${c.lift == null ? '' : ` · gấp ${fmtDec(c.lift, 1)} lần`}`}
            />
          ))}
        </ul>
      )}
    </ChartCard>
  );
}
