import { useMemo } from 'react';
import { apiGet } from '../api/client';
import { ChatLauncher } from '../components/chat/ChatLauncher';
import { ContextForm } from '../components/doctor/ContextForm';
import { CoReportedCard } from '../components/doctor/CoReportedCard';
import { ModelHintCard } from '../components/doctor/ModelHintCard';
import { OnsetCard } from '../components/doctor/OnsetCard';
import { PrevalenceCard } from '../components/doctor/PrevalenceCard';
import { SeverityCard } from '../components/doctor/SeverityCard';
import { useAuth } from '../lib/auth';
import { CHAT_DISCLAIMER } from '../lib/chatLabels';
import { type DoctorQuery, useDoctorParams } from '../lib/doctorParams';
import { fmtDay, valueLabel } from '../lib/exploreLabels';
import { fmtInt } from '../lib/format';
import { symptomLabel } from '../lib/symptom_vi';
import { useApi } from '../lib/useApi';

// Số nút chọn nhanh: phải khớp QUICK_PICKS ở api/warmup.py để hồ sơ của các nút này đã nằm sẵn trong cache.
const QUICK_PICKS = 6;

function describeContext(q: DoctorQuery): string {
  const parts = [
    q.manufacturer && `vắc xin ${valueLabel('manufacturer', q.manufacturer)}`,
    q.age_group && `nhóm tuổi ${valueLabel('age_group', q.age_group)}`,
    q.sex && `giới tính ${valueLabel('sex', q.sex)}`,
  ].filter(Boolean);
  return parts.length ? ` (${parts.join(', ')})` : '';
}

export function Doctor() {
  const { session } = useAuth();
  const { applied, by, apply, setBy } = useDoctorParams();
  const symptom = applied.symptom;

  const period = useApi(() => apiGet('/explore/period'), 'doctor:period');
  const per = period.data?.data;
  const multiYear = !!per?.data_min && !!per.data_max && per.data_min.slice(0, 4) !== per.data_max.slice(0, 4);

  const picks = useApi(
    () => apiGet('/dimensions/{dim}', { path: { dim: 'symptom' }, query: { limit: QUICK_PICKS } }),
    'doctor:picks',
  );

  const key = JSON.stringify([symptom, applied.manufacturer, applied.age_group, applied.sex, by]);
  const res = useApi(
    () =>
      symptom
        ? apiGet('/doctor/symptom-profile', { query: { ...applied, symptom, by } })
        : (Promise.resolve(undefined) as never),
    `doctor:${key}`,
  );
  const d = res.data?.data;
  const basis = useMemo(
    () =>
      d && symptom
        ? `Dựa trên ${fmtInt(d.n)} báo cáo có “${symptomLabel(symptom)}”${describeContext(applied)}, trong ${fmtInt(d.context_reports)} báo cáo cùng bối cảnh.`
        : undefined,
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [d, symptom, key],
  );

  return (
    <div className="doctor-page">
      <div className="doctor-banner" role="note">
        {CHAT_DISCLAIMER}
      </div>
      <header className="doctor-head">
        <h1>Tra cứu triệu chứng sau tiêm</h1>
        {session?.role === 'admin' && <p className="doctor-adminnote">Đang xem giao diện bác sĩ.</p>}
        <p className="muted">
          {per?.data_min && per.data_max
            ? `Dữ liệu báo cáo ${fmtDay(per.data_min)}–${fmtDay(per.data_max)} (ngày VAERS nhận báo cáo), toàn bộ giai đoạn.`
            : period.loading
              ? 'Đang tải khoảng thời gian dữ liệu…'
              : 'Chưa có dữ liệu báo cáo.'}
        </p>
      </header>

      <ContextForm applied={applied} onApply={apply} basis={basis} />

      {!symptom ? (
        <section className="card doctor-empty">
          <h2>Chọn một triệu chứng để bắt đầu</h2>
          <p className="muted">Hoặc bấm một trong các triệu chứng được báo cáo nhiều nhất:</p>
          {picks.error ? (
            <p className="error" role="alert">
              Không tải được danh sách gợi ý: {picks.error}
            </p>
          ) : (
            <div className="doctor-picks">
              {(picks.data?.data ?? []).map((r) => (
                <button key={r.value} type="button" className="btn-ghost" onClick={() => apply({ ...applied, symptom: r.value })}>
                  {symptomLabel(r.value)}
                  <span className="muted"> · {fmtInt(r.n_reports)} báo cáo</span>
                </button>
              ))}
            </div>
          )}
        </section>
      ) : (
        <>
          <div className="grid-2">
            <SeverityCard res={res} />
            <OnsetCard res={res} />
          </div>
          <PrevalenceCard res={res} by={by} onBy={setBy} multiYear={multiYear} />
          <div className="grid-2">
            <CoReportedCard res={res} />
            <ModelHintCard />
          </div>
        </>
      )}
      <ChatLauncher />
    </div>
  );
}
