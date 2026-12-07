import { useEffect, useState } from 'react';
import { useLocation } from 'react-router-dom';
import { apiGet } from '../api/client';
import { BatchesCard } from '../components/admin/BatchesCard';
import { ChangesCard } from '../components/admin/ChangesCard';
import { ModelSection } from '../components/admin/ModelSection';
import { PipelineDialog } from '../components/admin/PipelineDialog';
import { QualityGateCard } from '../components/admin/QualityGateCard';
import { StatusTiles } from '../components/admin/StatusTiles';
import { fmtAsOf } from '../lib/format';
import { useApi } from '../lib/useApi';

export function Admin() {
  const summary = useApi(() => apiGet('/admin/summary'), 'admin:summary');
  const [dialog, setDialog] = useState(false);
  const { hash } = useLocation();

  // Router không tự cuộn tới #model sau khi trang dựng xong.
  useEffect(() => {
    if (hash !== '#model') return;
    const id = window.setTimeout(() => document.getElementById('model')?.scrollIntoView({ block: 'start' }), 50);
    return () => window.clearTimeout(id);
  }, [hash]);

  return (
    <div className="admin-page">
      <header className="admin-head">
        <div>
          <h1>Trung tâm vận hành dữ liệu</h1>
          <p className="sub">
            Thời gian trên trang này là lúc ta nạp dữ liệu (meta.ingestion_batch), trừ khi ghi “ngày nhận” (recvdate: ngày VAERS nhận báo cáo).
            {summary.data?.meta.as_of && ` Lô nạp thành công gần nhất: ${fmtAsOf(summary.data.meta.as_of)}.`}
          </p>
        </div>
        <button type="button" className="btn-ghost" onClick={() => setDialog(true)}>
          Chạy lại pipeline
        </button>
      </header>

      <StatusTiles res={summary} />
      <BatchesCard />
      <div className="admin-row">
        <QualityGateCard summary={summary} />
        <ChangesCard />
      </div>
      <ModelSection />
      {dialog && <PipelineDialog onClose={() => setDialog(false)} />}
    </div>
  );
}
