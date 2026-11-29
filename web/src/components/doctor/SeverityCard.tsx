import { OUTCOME_LABEL } from '../../lib/exploreLabels';
import { fmtInt } from '../../lib/format';
import { ChartCard } from '../ChartCard';
import { cardState, HBar, NoReports, type ProfileRes, share, SMALL_SAMPLE_WARNING, Skeleton } from './shared';

export function SeverityCard({ res }: { res: ProfileRes }) {
  const d = res.data?.data;
  return (
    <ChartCard
      title="Mức độ nghiêm trọng"
      subtitle={
        d
          ? `Trong ${fmtInt(d.n)} báo cáo có triệu chứng này, tỷ lệ báo cáo ghi nhận từng kết cục. Mẫu số mỗi dòng: ${fmtInt(d.n)} báo cáo.`
          : 'Tỷ lệ báo cáo ghi nhận từng kết cục trong các báo cáo có triệu chứng này.'
      }
      n={d?.n}
      meta={res.data?.meta}
      state={cardState(res)}
      warnings={[d?.small_sample && SMALL_SAMPLE_WARNING]}
      notes={['Nghiêm trọng = nhập viện, đe dọa tính mạng, khuyết tật hoặc tử vong (không tính cấp cứu). Một báo cáo có thể có nhiều kết cục. Kết cục được ghi trong báo cáo, không chứng minh do vắc xin gây ra.']}
    >
      {!d ? (
        <Skeleton />
      ) : d.n === 0 ? (
        <NoReports />
      ) : (
        <ul className="hbars">
          {d.severity.flags.map((f) => (
            <HBar key={f.outcome} label={OUTCOME_LABEL[f.outcome]} value={f.pct} caption={share(f)} />
          ))}
          <HBar strong label="Nghiêm trọng (một trong bốn kết cục trên, trừ cấp cứu)" value={d.severity.serious.pct} caption={share(d.severity.serious)} />
        </ul>
      )}
    </ChartCard>
  );
}
