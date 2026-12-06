import { fmtInt } from '../../lib/format';
import { StatusBadge, type Tone } from '../QualityBadge';
import { summarizeShift, useEdaComparison, type ShiftState, type Workflow } from './EdaComparison';

const SHOWN = 3;

const LOOK: Record<ShiftState, { tone: Tone; label: string }> = {
  ok: { tone: 'good', label: 'Ổn định' },
  review: { tone: 'warning', label: 'Cần xem' },
  insufficient: { tone: 'neutral', label: 'Chưa đủ mẫu' },
  unavailable: { tone: 'neutral', label: 'Chưa so sánh được' },
};

/** Một dòng trạng thái dịch chuyển phân bố (PSI) giữa hai kỳ. Ngưỡng là thử nghiệm, chưa hiệu chỉnh. */
export function ShiftStrip({ workflow, only }: { workflow: Workflow; only?: string[] }) {
  const { group, response } = useEdaComparison(workflow);
  const data = !response.loading ? response.data?.data : undefined;
  if (!data) return null;
  const shift = summarizeShift(workflow, data, group, only);
  const look = LOOK[shift.state];
  return (
    <div className={`shift-strip shift-${shift.state}`} title="PSI > 0,12 (ngưỡng tạm thời)">
      <StatusBadge tone={look.tone}>{look.label}</StatusBadge>
      {shift.flagged.length > 0 && (
        <span className="shift-flagged" title={shift.flagged.join(', ')}>
          {shift.flagged.slice(0, SHOWN).join(', ')}
          {shift.flagged.length > SHOWN && ` +${shift.flagged.length - SHOWN}`}
        </span>
      )}
      {shift.baseN != null && (
        <span className="shift-n">
          n {fmtInt(shift.baseN)} → {fmtInt(shift.currentN)}
        </span>
      )}
    </div>
  );
}
