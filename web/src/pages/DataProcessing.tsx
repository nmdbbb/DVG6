import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import type * as echarts from 'echarts';
import { apiGetJson, apiPostJson } from '../api/client';
import { Chart } from '../components/Chart';
import { NoiseSensitivity } from '../components/admin/NoiseSensitivity';
import { StatusBadge } from '../components/QualityBadge';
import { fmtDateTime } from '../lib/format';
import type { chartTokens } from '../lib/theme';
import { DataQualityAssessment } from './DataQualityAssessment';

type StageStatus = 'pending' | 'running' | 'success' | 'failed';
type Stage = { label: string; status: StageStatus };
type TransformState = {
  run_id: string | null;
  status: 'idle' | 'running' | 'success' | 'failed';
  current_stage: string | null;
  started_at: string | null;
  finished_at: string | null;
  stages: Record<'raw' | 'staging' | 'core' | 'analytics' | 'quality', Stage>;
  logs: { at: string; message: string }[];
};
type Envelope<T> = { data: T };
type NoiseCandidate = {
  report_key: string;
  n_selected_symptoms: number;
  knn_hamming_score: number;
  rare_pattern_score: number;
  rarest_pattern_in_report: string;
  rarest_pattern_sample_support: number;
  knn_review: boolean;
  pattern_review: boolean;
  is_flagged: boolean;
  review_reason: string;
};
type NoiseReviewState = {
  run_id: string | null;
  status: 'idle' | 'running' | 'success' | 'failed';
  started_at: string | null;
  finished_at: string | null;
  settings: { sample_size_requested: number; sample_size_used: number; min_prevalence_pct: number; max_symptoms: number; symptoms_used: number; k: number; review_percentile: number } | null;
  summary: { warehouse_reports: number; knn_candidates: number; rare_pattern_candidates: number; overlap_candidates: number; unique_candidates: number } | null;
  points: NoiseCandidate[];
  symptoms: { symptom: string; report_count: number; prevalence_pct: number }[];
  notice: string;
  error: string | null;
};
type NoiseReportDetail = { report_key: number; recvdate: string | null; symptoms: string[] };

const EMPTY_NOISE: NoiseReviewState = {
  run_id: null, status: 'idle', started_at: null, finished_at: null, settings: null,
  summary: null, points: [], symptoms: [],
  notice: 'Điểm bất thường chỉ gợi ý rà soát; không tự sửa hoặc loại báo cáo.', error: null,
};

const EMPTY: TransformState = {
  run_id: null,
  status: 'idle',
  current_stage: null,
  started_at: null,
  finished_at: null,
  stages: {
    raw: { label: 'Dữ liệu thô', status: 'pending' },
    staging: { label: 'Giai đoạn trung gian (Staging)', status: 'pending' },
    core: { label: 'Biến đổi (Transform)', status: 'pending' },
    analytics: { label: 'Tạo các bảng phân tích', status: 'pending' },
    quality: { label: 'Đánh giá chất lượng', status: 'pending' },
  },
  logs: [],
};
const ORDER: (keyof TransformState['stages'])[] = ['raw', 'staging', 'core', 'analytics', 'quality'];

function noiseScatterOption(points: NoiseCandidate[], selectedKey: string | null) {
  return (t: ReturnType<typeof chartTokens>): echarts.EChartsCoreOption => {
    const toDatum = (point: NoiseCandidate) => ({
      name: point.report_key,
      value: [point.knn_hamming_score, point.rare_pattern_score],
      report_key: point.report_key,
      n_selected_symptoms: point.n_selected_symptoms,
      knn_hamming_score: point.knn_hamming_score,
      rare_pattern_score: point.rare_pattern_score,
      rarest_pattern_in_report: point.rarest_pattern_in_report,
      rarest_pattern_sample_support: point.rarest_pattern_sample_support,
      knn_review: point.knn_review,
      pattern_review: point.pattern_review,
      is_flagged: point.is_flagged,
      review_reason: point.review_reason,
      symbolSize: point.report_key === selectedKey ? 13 : point.is_flagged ? 9 : 6,
    });
    const normal = points.filter((point) => !point.is_flagged);
    const flagged = points.filter((point) => point.is_flagged);
    return {
      legend: { top: 4, data: ['Không bị gắn cờ', 'Cần rà soát'], textStyle: { color: t.textSecondary } },
      grid: { left: 70, right: 24, top: 42, bottom: 58 },
      xAxis: {
        type: 'value', name: 'Khoảng cách Hamming trung bình tới k láng giềng', nameLocation: 'middle', nameGap: 38,
        axisLabel: { color: t.muted }, axisLine: { lineStyle: { color: t.axis } },
        splitLine: { lineStyle: { color: t.grid } },
      },
      yAxis: {
        type: 'value', name: 'Điểm hiếm mẫu', nameLocation: 'middle', nameGap: 48,
        axisLabel: { color: t.muted }, axisLine: { lineStyle: { color: t.axis } },
        splitLine: { lineStyle: { color: t.grid } },
      },
      tooltip: {
        trigger: 'item',
        formatter: (raw: unknown) => {
          const p = (raw as { data?: ReturnType<typeof toDatum> }).data;
          if (!p) return '';
          return `<strong>${p.is_flagged ? 'Cần rà soát' : 'Không bị gắn cờ'}</strong><br/>Mã báo cáo: ${p.report_key}<br/>k-NN: ${p.knn_hamming_score.toFixed(4)}<br/>Điểm hiếm mẫu: ${p.rare_pattern_score.toFixed(4)}<br/>Nhấn để xem chi tiết`;
        },
      },
      series: [
        { name: 'Không bị gắn cờ', type: 'scatter', data: normal.map(toDatum), itemStyle: { color: t.series1, opacity: 0.48 }, emphasis: { focus: 'self', itemStyle: { opacity: 1, borderColor: t.text, borderWidth: 1 } } },
        { name: 'Cần rà soát', type: 'scatter', data: flagged.map(toDatum), itemStyle: { color: t.critical, opacity: 0.86 }, emphasis: { focus: 'self', itemStyle: { opacity: 1, borderColor: t.text, borderWidth: 1 } } },
      ],
    };
  };
}

function statusTone(status: TransformState['status']) {
  if (status === 'running') return 'warning' as const;
  if (status === 'success') return 'good' as const;
  if (status === 'failed') return 'critical' as const;
  return 'neutral' as const;
}

function statusLabel(status: TransformState['status'] | StageStatus) {
  return ({ idle: 'Chưa chạy', pending: 'Chờ xử lý', running: 'Đang chạy', success: 'Thành công', failed: 'Thất bại' })[status];
}

export function DataProcessing() {
  const [state, setState] = useState<TransformState>(EMPTY);
  const [noise, setNoise] = useState<NoiseReviewState>(EMPTY_NOISE);
  const [selectedNoiseKey, setSelectedNoiseKey] = useState<string | null>(null);
  const [selectedNoiseDetail, setSelectedNoiseDetail] = useState<NoiseReportDetail | null>(null);
  const [noiseDetailLoading, setNoiseDetailLoading] = useState(false);
  const [noiseDetailError, setNoiseDetailError] = useState<string | null>(null);
  const noiseDetailRequest = useRef(0);
  const [loading, setLoading] = useState(true);
  const [starting, setStarting] = useState(false);
  const [startingNoise, setStartingNoise] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const refresh = useCallback(async () => {
    try {
      const response = await apiGetJson<Envelope<TransformState>>('/processing/transform');
      setState(response.data);
      setError(null);
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : String(cause));
    } finally {
      setLoading(false);
    }
  }, []);

  const refreshNoise = useCallback(async () => {
    try {
      const response = await apiGetJson<Envelope<NoiseReviewState>>('/processing/noise-review');
      setNoise(response.data);
    } catch (cause) {
      setNoise((current) => ({ ...current, error: cause instanceof Error ? cause.message : String(cause) }));
    }
  }, []);

  useEffect(() => {
    void refresh();
    void refreshNoise();
    const timer = window.setInterval(() => void refresh(), 2000);
    return () => window.clearInterval(timer);
  }, [refresh]);

  useEffect(() => {
    if (noise.status !== 'running') return;
    const timer = window.setInterval(() => void refreshNoise(), 3000);
    return () => window.clearInterval(timer);
  }, [noise.status, refreshNoise]);

  async function startTransform() {
    setStarting(true);
    setError(null);
    try {
      await apiPostJson<Envelope<{ accepted: boolean; run_id: string }>>('/processing/transform', {});
      await refresh();
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : String(cause));
    } finally {
      setStarting(false);
    }
  }

  async function startNoiseReview() {
    setStartingNoise(true);
    noiseDetailRequest.current += 1;
    setSelectedNoiseKey(null);
    setSelectedNoiseDetail(null);
    setNoiseDetailError(null);
    setNoise((current) => ({ ...current, error: null }));
    try {
      await apiPostJson<Envelope<{ accepted: boolean; run_id: string }>>('/processing/noise-review', {
        sample_size: 5000,
        min_prevalence_pct: 0.5,
        max_symptoms: 100,
        k: 10,
      });
      await refreshNoise();
    } catch (cause) {
      setNoise((current) => ({ ...current, error: cause instanceof Error ? cause.message : String(cause) }));
    } finally {
      setStartingNoise(false);
    }
  }

  async function selectNoisePoint(reportKey: string) {
    const requestId = ++noiseDetailRequest.current;
    setSelectedNoiseKey(reportKey);
    setSelectedNoiseDetail(null);
    setNoiseDetailError(null);
    setNoiseDetailLoading(true);
    try {
      const response = await apiGetJson<Envelope<NoiseReportDetail>>(
        `/processing/noise-review/report/${encodeURIComponent(reportKey)}`,
      );
      if (noiseDetailRequest.current === requestId) setSelectedNoiseDetail(response.data);
    } catch (cause) {
      if (noiseDetailRequest.current === requestId) {
        setNoiseDetailError(cause instanceof Error ? cause.message : String(cause));
      }
    } finally {
      if (noiseDetailRequest.current === requestId) setNoiseDetailLoading(false);
    }
  }

  const noiseOption = useMemo(
    () => noiseScatterOption(noise.points, selectedNoiseKey),
    [noise.points, selectedNoiseKey],
  );
  const selectedNoisePoint = noise.points.find((point) => point.report_key === selectedNoiseKey);

  const canStart = state.status !== 'running' && !starting;
  return (
    <>
      <h1>Xử lý dữ liệu</h1>

      <section className="card processing-controls">
        <div>
          <h2>Chuyển đổi dữ liệu trong kho</h2>
        </div>
        <div className="processing-actions">
          <StatusBadge tone={statusTone(state.status)}>
            {statusLabel(state.status)}
          </StatusBadge>
          <button className="ingestion-submit" type="button" disabled={!canStart} onClick={startTransform}>
            {starting ? 'Đang khởi chạy…' : state.status === 'running' ? 'Đang chuyển đổi…' : 'Chuyển đổi và đánh giá chất lượng'}
          </button>
        </div>
      </section>

      {error && <p className="error processing-error">{error}</p>}

      <section className="card">
        <header className="card-head">
          <div>
            <h2>Luồng chuyển đổi</h2>
            <p className="provenance processing-run-meta">
              {state.run_id ? `Lần chạy ${state.run_id}` : 'Chưa có lần chuyển đổi trong phiên API này'}
              {state.started_at ? ` · Bắt đầu ${fmtDateTime(state.started_at)}` : ''}
              {state.finished_at ? ` · Kết thúc ${fmtDateTime(state.finished_at)}` : ''}
            </p>
          </div>
          {loading && <span className="muted">Đang tải…</span>}
        </header>
        <div className="processing-flow" aria-label="Các tầng chuyển đổi dữ liệu">
          {ORDER.map((key, index) => {
            const stage = state.stages[key];
            const previous = index > 0 ? state.stages[ORDER[index - 1]] : null;
            return (
              <div className="processing-flow-item" key={key}>
                {previous && <div className={`processing-connector ${previous.status === 'success' ? 'complete' : previous.status === 'failed' ? 'failed' : ''}`} aria-hidden="true" />}
                <div className={`processing-node ${stage.status}`} aria-current={stage.status === 'running' ? 'step' : undefined} aria-label={`${stage.label}: ${statusLabel(stage.status)}`}>
                  <span className="processing-node-icon" aria-hidden="true">
                    {stage.status === 'success' ? '✓' : stage.status === 'failed' ? '×' : stage.status === 'running' ? '…' : String(index + 1)}
                  </span>
                  <strong>{stage.label}</strong>
                </div>
              </div>
            );
          })}
        </div>
        {state.current_stage && state.status === 'running' && <p className="card-note">Đang chạy: <strong>{state.stages[state.current_stage as keyof TransformState['stages']]?.label ?? state.current_stage}</strong></p>}
      </section>

      <section className="card">
        <header className="card-head">
          <div>
            <h2>{state.status === 'failed' ? 'Nhật ký lỗi' : 'Nhật ký chuyển đổi'}</h2>
          </div>
          <button className="btn-ghost" type="button" onClick={() => void refresh()}>Làm mới</button>
        </header>
        {state.logs.length ? (
          <ol className="processing-log" aria-live="polite">
            {state.logs.map((entry, index) => (
              <li key={`${entry.at}-${index}`} className={entry.message.toLowerCase().includes('error') || entry.message.toLowerCase().includes('failed') ? 'error-line' : ''}>
                <time>{fmtDateTime(entry.at)}</time><code>{entry.message}</code>
              </li>
            ))}
          </ol>
        ) : <p className="muted">{loading ? 'Đang tải trạng thái chuyển đổi…' : 'Chưa có nhật ký chuyển đổi.'}</p>}
      </section>
      <section className="processing-quality-section">
        <header className="card-head">
          <div>
            <h2>Đánh giá chất lượng sau chuyển đổi</h2>
          </div>
        </header>
        <DataQualityAssessment key={`${state.run_id}-${state.stages.quality.status}`} showHeading={false} />
      </section>

      <section className="card noise-review-card">
        <header className="card-head">
          <div>
            <h2>Rà soát hồ sơ bất thường</h2>
          </div>
          <div className="processing-actions">
            <StatusBadge tone={noise.status === 'running' ? 'warning' : noise.status === 'success' ? 'good' : noise.status === 'failed' ? 'critical' : 'neutral'}>
              {noise.status === 'running' ? 'Đang rà soát' : noise.status === 'success' ? 'Đã hoàn tất' : noise.status === 'failed' ? 'Thất bại' : 'Chưa chạy'}
            </StatusBadge>
            <button className="ingestion-submit" type="button" disabled={noise.status === 'running' || startingNoise || state.status === 'running'} onClick={startNoiseReview}>
              {startingNoise || noise.status === 'running' ? 'Đang rà soát…' : 'Chạy rà soát noise'}
            </button>
          </div>
        </header>
        <p className="noise-review-notice">Điểm bất thường chỉ gợi ý rà soát, không tự sửa hoặc loại báo cáo. Nhấn điểm để xem chi tiết.</p>
        {noise.error && <p className="error processing-error">{noise.error}</p>}
        {noise.summary && noise.settings ? (
          <>
            <div className="noise-review-stats">
              <article><span>Báo cáo trong kho</span><strong>{noise.summary.warehouse_reports.toLocaleString('vi-VN')}</strong></article>
              <article><span>Hồ sơ cần rà soát</span><strong>{noise.summary.unique_candidates.toLocaleString('vi-VN')}</strong></article>
              <article><span>Trùng cả hai tín hiệu</span><strong>{noise.summary.overlap_candidates.toLocaleString('vi-VN')}</strong></article>
              <article><span>Phạm vi tính</span><strong>{noise.settings.sample_size_used.toLocaleString('vi-VN')} báo cáo · {noise.settings.symptoms_used} triệu chứng</strong></article>
            </div>
            <p className="provenance noise-review-config">
              Mẫu {noise.settings.sample_size_used.toLocaleString('vi-VN')} · phổ biến ≥ {noise.settings.min_prevalence_pct}% · k = {noise.settings.k} · gắn cờ top {100 - noise.settings.review_percentile}%
              {noise.finished_at ? ` · Hoàn tất ${fmtDateTime(noise.finished_at)}` : ''}
            </p>
            <h3 className="noise-chart-heading">Biểu đồ 2D điểm bất thường</h3>
            <div className="noise-chart-legend-note"><span className="noise-legend-dot normal" /> Không bị gắn cờ <span className="noise-legend-dot flagged" /> Có ít nhất một điểm vượt ngưỡng rà soát.</div>
            <Chart
              option={noiseOption}
              height={420}
              renderer="canvas"
              ariaLabel="Biểu đồ phân tán điểm k-NN Hamming và điểm hiếm mẫu của các báo cáo"
              onPointClick={(raw) => {
                const data = raw as { report_key?: string } | undefined;
                if (data?.report_key) void selectNoisePoint(data.report_key);
              }}
            />
            {selectedNoisePoint ? (
              <section className="noise-point-detail" aria-live="polite">
                <div className="noise-point-detail-head">
                  <div><h3>Chi tiết báo cáo được chọn</h3><code>{selectedNoisePoint.report_key}</code></div>
                  <StatusBadge tone={selectedNoisePoint.is_flagged ? 'critical' : 'neutral'}>
                    {selectedNoisePoint.is_flagged ? `Cần rà soát · ${selectedNoisePoint.review_reason}` : 'Không bị gắn cờ'}
                  </StatusBadge>
                </div>
                <dl>
                  <div><dt>Số triệu chứng trong vector</dt><dd>{selectedNoisePoint.n_selected_symptoms}</dd></div>
                  <div><dt>Khoảng cách Hamming k-NN</dt><dd>{selectedNoisePoint.knn_hamming_score.toFixed(4)}{selectedNoisePoint.knn_review ? ' · vượt ngưỡng' : ''}</dd></div>
                  <div><dt>Điểm hiếm mẫu</dt><dd>{selectedNoisePoint.rare_pattern_score.toFixed(4)}{selectedNoisePoint.pattern_review ? ' · vượt ngưỡng' : ''}</dd></div>
                  <div><dt>Mẫu triệu chứng hiếm nhất</dt><dd>{selectedNoisePoint.rarest_pattern_in_report}</dd></div>
                  <div><dt>Số báo cáo có mẫu này trong mẫu phân tích</dt><dd>{selectedNoisePoint.rarest_pattern_sample_support.toLocaleString('vi-VN')}</dd></div>
                </dl>
                <div className="noise-selected-symptoms">
                  <h4>Thông tin báo cáo</h4>
                  {noiseDetailLoading ? <p className="muted">Đang tải thông tin báo cáo…</p> : null}
                  {noiseDetailError && <p className="error">{noiseDetailError}</p>}
                  {selectedNoiseDetail && (
                    <>
                      <p>Ngày nhận: <strong>{selectedNoiseDetail.recvdate ? fmtDateTime(selectedNoiseDetail.recvdate) : 'Không rõ'}</strong></p>
                      <p>Triệu chứng: {selectedNoiseDetail.symptoms.length ? selectedNoiseDetail.symptoms.join(', ') : 'Không có triệu chứng được ánh xạ'}</p>
                    </>
                  )}
                </div>
                <NoiseSensitivity reportKey={selectedNoisePoint.report_key} runId={noise.run_id} />
              </section>
            ) : <p className="muted">Chưa chọn điểm nào. Nhấn vào một điểm trên biểu đồ để mở chi tiết tại đây.</p>}
            {!noise.points.some((point) => point.is_flagged) && <p className="muted">Không có hồ sơ vượt ngưỡng rà soát trong mẫu này.</p>}
          </>
        ) : (
          <p className="muted">{noise.status === 'running' ? 'Đang lấy mẫu và tính điểm…' : 'Chưa có kết quả. Cấu hình mặc định: 5.000 báo cáo, tối đa 100 triệu chứng, k = 10.'}</p>
        )}
      </section>
    </>
  );
}
