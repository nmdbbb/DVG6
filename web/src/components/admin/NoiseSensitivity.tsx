import { apiGetJson } from '../../api/client';
import { fmtInt } from '../../lib/format';
import { symptomLabel } from '../../lib/symptom_vi';
import { useApi } from '../../lib/useApi';

type Counts = { all: number; without_report: number; without_flagged: number };
type Measure = Counts & { label: string };
type Sensitivity = {
  report_key: string;
  is_flagged: boolean;
  total: Counts;
  flagged_reports: number;
  symptoms: Measure[];
  pair: Measure | null;
};

/** Đổi tương đối từ 5% trở lên thì tô đậm: đủ lớn để làm lệch chỉ số dùng cho phân tích. */
const NOTABLE = 0.05;

const COLUMNS: (keyof Counts)[] = ['all', 'without_report', 'without_flagged'];

function relChange(m: Counts) {
  return m.all ? Math.abs(m.without_flagged - m.all) / m.all : 0;
}

function share(n: number, total: number) {
  return total ? `${(100 * n / total).toLocaleString('vi-VN', { maximumFractionDigits: 3 })}%` : '—';
}

function Row({ label, m, total }: { label: string; m: Counts; total: Counts }) {
  return (
    <tr>
      <th scope="row">{label}</th>
      {COLUMNS.map((c) => (
        <td key={c} className={`num${c !== 'all' && m.all && Math.abs(m[c] - m.all) / m.all >= NOTABLE ? ' sens-shift' : ''}`}>
          {fmtInt(m[c])}
          <small>{share(m[c], total[c])}</small>
        </td>
      ))}
    </tr>
  );
}

/** Các chỉ số báo cáo đang chọn tham gia, ở ba mức: giữ tất cả, bỏ báo cáo này, bỏ mọi báo cáo gắn cờ. */
export function NoiseSensitivity({ reportKey, runId }: { reportKey: string; runId: string | null }) {
  const res = useApi(
    () => apiGetJson<{ data: Sensitivity }>(`/processing/noise-review/report/${encodeURIComponent(reportKey)}/sensitivity`),
    `noise-sens:${runId}:${reportKey}`,
  );
  if (res.loading) return <p className="muted">Đang tính độ nhạy…</p>;
  if (res.error) return <p className="error">{res.error}</p>;
  const d = res.data?.data;
  if (!d) return null;
  const symptoms = [...d.symptoms].sort((a, b) => relChange(b) - relChange(a));
  return (
    <div className="noise-sensitivity">
      <h4>Độ nhạy</h4>
      <div className="table-wrap">
        <table>
          <thead>
            <tr>
              <th scope="col">Chỉ số</th>
              <th scope="col" className="num">Tất cả</th>
              <th scope="col" className="num">Bỏ báo cáo này</th>
              <th scope="col" className="num">Bỏ {fmtInt(d.flagged_reports)} gắn cờ</th>
            </tr>
          </thead>
          <tbody>
            {d.pair && <Row label={d.pair.label.split(' + ').map(symptomLabel).join(' + ')} m={d.pair} total={d.total} />}
            {symptoms.map((m) => <Row key={m.label} label={symptomLabel(m.label)} m={m} total={d.total} />)}
            <Row label="Tổng báo cáo" m={d.total} total={d.total} />
          </tbody>
        </table>
      </div>
    </div>
  );
}
