import { apiGet } from '../../api/client';
import { useApi } from '../../lib/useApi';
import { ChartCard } from '../ChartCard';

/** Chỉ gọi /analysis/model. Chưa có mô hình active: huy hiệu "Đang phát triển". Có mô hình: chỉ nêu phiên bản, không tạo dự báo. */
export function ModelHintCard() {
  const res = useApi(() => apiGet('/analysis/model'), 'doctor:model');
  const model = res.data?.data[0];
  return (
    <ChartCard title="Gợi ý từ mô hình" state={{ loading: res.loading && !res.data, error: res.error }}>
      {model ? (
        <p>
          Có mô hình hỗ trợ (phiên bản <strong>{model.model_version}</strong>). Dự báo theo từng ca chưa mở cho bác sĩ.
        </p>
      ) : (
        <p className="card-empty">
          <span className="badge badge-neutral">Đang phát triển</span>
          <br />
          <span className="muted">Gợi ý từ mô hình sẽ hiện ở đây khi mô hình được nhóm phát triển bàn giao và phê duyệt.</span>
        </p>
      )}
    </ChartCard>
  );
}
