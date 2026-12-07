import { useAuth } from '../lib/auth';
import { apiGet } from '../api/client';
import { AssociationCard } from '../components/analysis/AssociationCard';
import { ModelCard } from '../components/analysis/ModelCard';
import { RulesCard } from '../components/analysis/RulesCard';
import { fmtAsOf } from '../lib/format';
import { useCan } from '../lib/permissions';
import { useApi } from '../lib/useApi';
import { Navigate, useLocation } from 'react-router-dom';
import { surveillanceAnalysisLocation } from '../lib/surveillanceNavigation';

export function Analysis() {
  const { session } = useAuth();
  const { search } = useLocation();
  return session?.role === 'doctor' ? <Navigate to={surveillanceAnalysisLocation(search)} replace /> : <AnalysisArtifacts />;
}

function AnalysisArtifacts() {
  const technical = useCan('technicalNames');
  // Phiên bản và as_of của phân tích lấy từ A3; card A3 tự gọi lại cùng endpoint (nhẹ, bảng chỉ vài dòng).
  const head = useApi(() => apiGet('/analysis/association'), 'analysis:head');
  const first = head.data?.data[0];

  return (
    <>
      <header className="analysis-head">
        <h1>Kết quả phân tích</h1>
        <p className="caveat">Liên hệ thống kê, không phải quan hệ nhân quả.</p>
        <p className="sub">
          Kết quả áp dụng cho toàn bộ tập dữ liệu, không theo bộ lọc hay kỳ của trang Khám phá. Mọi số là số báo cáo VAERS,
          không phải tỷ lệ mắc.
        </p>
        <p className="sub">
          {first ? (
            <>
              Phiên bản phân tích: {technical ? <code>{first.analysis_version}</code> : first.analysis_version} · Cập nhật
              lúc {fmtAsOf(first.as_of)}
            </>
          ) : head.loading ? (
            'Đang tải phiên bản phân tích…'
          ) : (
            'Chưa có phiên bản phân tích nào được nạp.'
          )}
        </p>
      </header>
      <AssociationCard />
      <RulesCard />
      <ModelCard />
    </>
  );
}
