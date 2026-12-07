import { Link } from 'react-router-dom';
import { apiGet } from '../../api/client';
import { fmtDec, METRIC_LABEL } from '../../lib/analysisLabels';
import { fmtInt } from '../../lib/format';
import { useCan } from '../../lib/permissions';
import { useApi } from '../../lib/useApi';
import { ChartCard } from '../ChartCard';
import { StatCard } from '../StatCard';

export function ModelCard() {
  const res = useApi(() => apiGet('/analysis/model'), 'analysis:model');
  const monitoring = useCan('modelMonitoring');
  const model = res.data?.data[0];
  const byName = new Map((model?.metrics ?? []).map((m) => [m.metric_name, m]));
  const metric = (name: string) => byName.get(name);
  const threshold = metric('f1')?.threshold ?? metric('precision')?.threshold ?? null;
  const evalN = Math.max(0, ...(model?.metrics ?? []).map((m) => m.n));
  const evalWindow = (model?.metrics ?? []).find((m) => m.eval_window)?.eval_window;
  const hasMatrix = ['tn', 'fp', 'fn', 'tp'].every((k) => metric(k) != null);
  const value = (name: string, digits = 3) => {
    const m = metric(name);
    return m ? fmtDec(m.metric_value, digits) : '—';
  };

  return (
    <ChartCard
      title="Mô hình dự báo triệu chứng"
      subtitle={
        model
          ? `Mục tiêu: ${model.target}. Huấn luyện trên báo cáo nhận (recvdate) ${model.train_window}. Metric tính trên tập holdout theo thời gian${evalWindow ? ` (${evalWindow})` : ''}, mẫu số: ${fmtInt(evalN)} mẫu holdout.`
          : 'Mô hình hỗ trợ dự báo triệu chứng; metric tính trên tập holdout theo thời gian.'
      }
      n={model ? `${fmtInt(evalN)} mẫu holdout` : undefined}
      meta={model ? res.data?.meta : undefined}
      state={{ loading: res.loading, error: res.error }}
      notes={[model && 'Mô hình là công cụ hỗ trợ tham khảo, không phải chẩn đoán và không chứng minh quan hệ nhân quả.']}
    >
      {res.loading && !res.data ? (
        <div className="skeleton" aria-label="Đang tải" />
      ) : !model ? (
        <p className="card-empty">
          <span className="badge badge-neutral">Chờ chốt target với nhóm</span>
          <br />
          <span className="muted">
            Chưa có mô hình đang chạy. Khi nhóm mô hình bàn giao kết quả đánh giá, các chỉ số sẽ hiện ở đây.
          </span>
        </p>
      ) : (
        <>
          <div className="stats">
            <StatCard label="PR-AUC" value={value('pr_auc')} info="Diện tích dưới đường precision-recall; phù hợp khi các lớp mất cân bằng." />
            <StatCard label="ROC-AUC" value={value('roc_auc')} info="Khả năng xếp hạng đúng báo cáo có và không có kết cục." />
            <StatCard
              label={`${METRIC_LABEL.f1}${threshold != null ? ` (ngưỡng ${fmtDec(threshold, 2)})` : ''}`}
              value={value('f1')}
              info="Trung bình điều hòa của precision và recall tại ngưỡng phân loại."
            />
            <StatCard label={METRIC_LABEL.brier} value={value('brier')} info="Sai số bình phương trung bình của xác suất dự báo; càng nhỏ càng tốt." />
            <StatCard
              label="Phiên bản mô hình"
              value={<span className="stat-sub">{model.model_version}</span>}
              hint={`Huấn luyện ngày ${new Date(model.trained_at).toLocaleDateString('vi-VN')}`}
            />
          </div>
          {hasMatrix && (
            <table className="confusion" aria-label="Ma trận nhầm lẫn">
              <thead>
                <tr>
                  <th />
                  <th>Dự báo: có</th>
                  <th>Dự báo: không</th>
                </tr>
              </thead>
              <tbody>
                <tr>
                  <th>Thực tế: có</th>
                  <td>{fmtInt(metric('tp')?.metric_value)}</td>
                  <td>{fmtInt(metric('fn')?.metric_value)}</td>
                </tr>
                <tr>
                  <th>Thực tế: không</th>
                  <td>{fmtInt(metric('fp')?.metric_value)}</td>
                  <td>{fmtInt(metric('tn')?.metric_value)}</td>
                </tr>
              </tbody>
            </table>
          )}
          {!model.metrics.length && <p className="muted">Mô hình chưa có metric đánh giá nào.</p>}
        </>
      )}
      {monitoring && (
        <Link className="model-link" to="/admin#model">
          Giám sát lệch phân phối và duyệt huấn luyện lại mô hình →
        </Link>
      )}
    </ChartCard>
  );
}
