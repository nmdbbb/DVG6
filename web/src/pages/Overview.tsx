import { apiGet, apiGetJson } from '../api/client';
import { axisStyle, Chart } from '../components/Chart';
import { StatCard } from '../components/StatCard';
import { fmtDateTime, fmtInt, timeAgo } from '../lib/format';
import { useApi } from '../lib/useApi';

const PROFILE_SCHEMAS = new Set(['raw', 'staging', 'core', 'analytics']);
type ReleaseSummary = { version: string; status: 'published' | 'revoked' | 'legacy'; quality_pct: number | string | null };
type ReleaseResponse = { data: { releases: ReleaseSummary[] } };

async function load() {
  const [layers, batches, qualityRuns, qualityChecks, catalog, releases] = await Promise.all([
    apiGet('/meta/layers'),
    apiGet('/meta/batches', { query: { limit: 100 } }),
    apiGet('/meta/quality/runs', { query: { limit: 20 } }),
    apiGet('/meta/quality'),
    apiGet('/catalog/tables'),
    apiGetJson<ReleaseResponse>('/publishing/releases'),
  ]);

  // Profiles are maintained per table/column by the quality job. Aggregate over
  // observed cells, excluding metadata tables and columns without a profile.
  const profiledTables = catalog.data.filter(
    (table) => PROFILE_SCHEMAS.has(table.schema_name) && table.row_count != null && table.row_count > 0,
  );
  const columnProfiles = await Promise.all(
    profiledTables.map((table) =>
      apiGet('/catalog/tables/{name}/columns', {
        path: { name: `${table.schema_name}.${table.table_name}` },
      }),
    ),
  );

  return { layers, batches, qualityRuns, qualityChecks, catalog, releases, profiledTables, columnProfiles };
}

const numberOf = (value: number | null | undefined) => (value == null ? '—' : fmtInt(value));
/** "v2026.12.06.963969…" → "v2026.12.06": phần ngày đủ để nhận ra; bản đầy đủ nằm ở tooltip. */
function shortVersion(version: string) {
  return version.split('.').slice(0, 3).join('.');
}

export function Overview() {
  const { data, error, loading } = useApi(load, 'data-management-overview');
  if (error) return <p className="error">Không tải được trang tổng quan dữ liệu: {error}</p>;

  const batches = data?.batches.data ?? [];
  const layers = data?.layers.data ?? [];
  const qualityRuns = data?.qualityRuns.data ?? [];
  const latestRun = qualityRuns[0];
  const latestChecks = data?.qualityChecks.data ?? [];
  const recentBatches = batches.filter((batch) => batch.status !== 'running');
  const successfulBatches = recentBatches.filter((batch) => batch.status === 'success').length;
  const duplicateRows = layers.find((table) => table.schema_name === 'core' && table.table_name === 'report_duplicate_map')?.row_count;
  const canonicalReports = layers.find((table) => table.schema_name === 'core' && table.table_name === 'fct_report')?.row_count;
  const profileTableMap = new Map((data?.catalog.data ?? []).map((table) => [`${table.schema_name}.${table.table_name}`, table]));

  let nullCells = 0;
  let profiledCells = 0;
  let profiledColumns = 0;
  for (let i = 0; i < (data?.profiledTables.length ?? 0); i += 1) {
    const table = data!.profiledTables[i];
    const rowCount = profileTableMap.get(`${table.schema_name}.${table.table_name}`)?.row_count ?? 0;
    for (const column of data!.columnProfiles[i].data) {
      if (column.null_count == null) continue;
      nullCells += column.null_count;
      profiledCells += rowCount;
      profiledColumns += 1;
    }
  }

  const failedCheckCount = latestRun ? latestRun.n_error_failed + latestRun.n_warning_failed : null;
  const latestFailedChecks = latestChecks.filter((check) => !check.passed);
  const lastSuccess = batches
    .filter((batch) => batch.status === 'success')
    .sort((a, b) => new Date(b.finished_at ?? b.started_at).getTime() - new Date(a.finished_at ?? a.started_at).getTime())[0];
  const qualityScore = latestRun && latestRun.n_checks > 0 ? (latestRun.n_passed / latestRun.n_checks) * 100 : null;
  const batchSuccessRate = recentBatches.length ? (successfulBatches / recentBatches.length) * 100 : null;
  const records = canonicalReports ?? null;
  const duplicateRatio = duplicateRows != null && canonicalReports != null && duplicateRows + canonicalReports > 0
    ? (duplicateRows / (duplicateRows + canonicalReports)) * 100
    : null;
  const missingRatio = profiledCells > 0 ? (nullCells / profiledCells) * 100 : null;
  const batchHistory = [...batches].reverse();
  const qualityHistory = [...qualityRuns].reverse();
  const latestRelease = data?.releases.data.releases.find((release) => release.status === 'published');
  const batchChartRows = batchHistory.slice(-10);
  const qualityChartRows = qualityHistory.slice(-10);

  return (
    <div className="overview-page">
      <h1>Tổng quan quản trị dữ liệu</h1>
      <p className="lede">
        Theo dõi tình trạng kho dữ liệu, kiểm tra chất lượng, độ mới và phiên bản đang phục vụ bác sĩ.
        Các chỉ số dưới đây mô tả hoạt động dữ liệu, không phải xu hướng biến cố sau tiêm.
      </p>

      <div className="stats overview-stats">
        <StatCard
          label="Tổng số bản ghi"
          value={numberOf(records)}
          hint="Báo cáo chuẩn trong core.fct_report"
          info="Đếm bảng fact báo cáo đã khử trùng lặp; không cộng dòng giữa các tầng vì cùng bản ghi nguồn có thể xuất hiện ở nhiều tầng."
          loading={loading}
        />
        <StatCard
          label="Điểm chất lượng dữ liệu"
          value={qualityScore == null ? '—' : `${qualityScore.toFixed(1)}%`}
          hint={latestRun ? `${fmtInt(latestRun.n_passed)}/${fmtInt(latestRun.n_checks)} kiểm tra đạt` : 'Chưa có lần đánh giá chất lượng'}
          info="Số kiểm tra đạt chia cho tổng số kiểm tra trong lần chạy gần nhất. Đây là điểm theo kiểm tra, không phải tỷ lệ bản ghi đạt."
          loading={loading}
        />
        <StatCard
          label="Tỷ lệ ô dữ liệu thiếu"
          value={missingRatio == null ? '—' : `${missingRatio.toFixed(2)}%`}
          hint={`${fmtInt(profiledColumns)} trường đã thống kê trong raw, staging, core và analytics`}
          info="Số ô NULL chia cho tổng số ô đã thống kê, có tính đến số dòng từng bảng. Bảng hoặc trường chưa có profile hiện tại sẽ không được tính."
          loading={loading}
        />
        <StatCard
          label="Tỷ lệ bản ghi trùng"
          value={duplicateRatio == null ? '—' : `${duplicateRatio.toFixed(2)}%`}
          hint={duplicateRows == null ? 'Chưa có thống kê bảng ánh xạ trùng lặp' : `${fmtInt(duplicateRows)} bản ghi trùng trong phạm vi xử lý`}
          info="Số dòng trong core.report_duplicate_map chia cho tổng dòng bảng này và báo cáo chuẩn trong core.fct_report. Áp dụng quy tắc khử trùng lặp hiện tại."
          loading={loading}
        />
        <StatCard
          label="Tỷ lệ nạp thành công"
          value={batchSuccessRate == null ? '—' : `${batchSuccessRate.toFixed(1)}%`}
          hint={`${fmtInt(successfulBatches)}/${fmtInt(recentBatches.length)} lần nạp hoàn tất đạt yêu cầu (tối đa 100 lần gần nhất)`}
          info="Số lô nạp thành công chia cho tổng số lô đã hoàn tất trong tối đa 100 lần gần nhất; không tính lô đang chạy."
          loading={loading}
        />
        <StatCard
          label="Độ mới dữ liệu"
          value={lastSuccess ? timeAgo(lastSuccess.finished_at ?? lastSuccess.started_at) : '—'}
          hint={lastSuccess ? `Lần nạp thành công gần nhất: ${fmtDateTime(lastSuccess.finished_at ?? lastSuccess.started_at)}` : 'Chưa ghi nhận lần nạp thành công'}
          info="Thời gian tính từ lúc lô nạp thành công gần nhất, không phải ngày xảy ra sự kiện trong dữ liệu nguồn."
          loading={loading}
        />
        <StatCard
          label="Số kiểm tra chưa đạt"
          value={numberOf(failedCheckCount)}
          hint={latestRun ? 'Số kiểm tra chưa đạt trong lần đánh giá gần nhất; chưa phải số bản ghi vi phạm' : 'Chưa có lần đánh giá chất lượng'}
          info="API hiện lưu số kiểm tra chưa đạt, chưa lưu số bản ghi riêng lẻ vi phạm từng quy tắc."
          loading={loading}
        />
        <StatCard
          label="Phiên bản đang phục vụ bác sĩ"
          value={latestRelease ? <span className="stat-version" title={latestRelease.version}>{shortVersion(latestRelease.version)}</span> : 'Chưa phát hành'}
          hint={latestRelease?.quality_pct != null ? `Quality ${Number(latestRelease.quality_pct).toFixed(1)}%` : undefined}
          info="Phiên bản release có trạng thái Đã xuất trong sổ công bố dữ liệu."
          loading={loading}
        />
      </div>

      <div className="grid-2">
        <section className="card">
          <header className="card-head">
            <div>
              <h2>Lịch sử các lần nạp dữ liệu</h2>
              <p className="provenance">Tối đa 10 lô gần nhất, phân loại theo trạng thái hoàn tất</p>
            </div>
          </header>
          <Chart
            ariaLabel="Trạng thái các lô nạp dữ liệu theo thời gian"
            height={280}
            option={(t) => ({
              grid: { left: 12, right: 16, top: 16, bottom: 56, containLabel: true },
              tooltip: {
                trigger: 'axis',
                axisPointer: { type: 'shadow' },
                formatter: (items: { dataIndex: number }[]) => {
                  const batch = batchChartRows[items[0]?.dataIndex];
                  return batch
                    ? `${fmtDateTime(batch.started_at)}<br/><b>${batch.status === 'success' ? 'Thành công' : batch.status === 'failed' ? 'Thất bại' : 'Đang chạy'}</b><br/>${batch.source_name} · ${batch.source_mode === 'mock' ? 'Mô phỏng' : 'Nguồn thật'}`
                    : '';
                },
              },
              xAxis: {
                type: 'category',
                data: batchChartRows.map((batch) => fmtDateTime(batch.started_at)),
                ...axisStyle(t),
                axisLabel: { color: t.muted, fontSize: 10, rotate: 35 },
              },
              yAxis: { type: 'value', min: 0, max: 1, interval: 1, ...axisStyle(t), axisLabel: { ...axisStyle(t).axisLabel, formatter: (v: number) => v === 1 ? 'Lần nạp' : '' } },
              series: [{
                name: 'Trạng thái lần nạp',
                type: 'bar',
                data: batchChartRows.map((batch) => ({
                  value: 1,
                  itemStyle: { color: batch.status === 'success' ? t.good : batch.status === 'failed' ? t.critical : t.warning },
                })),
                barMaxWidth: 24,
                itemStyle: { borderRadius: [4, 4, 0, 0] },
              }],
            })}
          />
          <p className="card-note">Mỗi cột là một lần nạp. Màu sắc biểu thị thành công, thất bại hoặc đang chạy.</p>
        </section>

        <section className="card">
          <header className="card-head">
            <div>
              <h2>Lịch sử điểm chất lượng dữ liệu</h2>
              <p className="provenance">Tỷ lệ kiểm tra đạt trên tổng số kiểm tra của từng lần chạy</p>
            </div>
          </header>
          <Chart
            ariaLabel="Điểm chất lượng dữ liệu qua các lần đánh giá"
            height={280}
            option={(t) => ({
              grid: { left: 12, right: 16, top: 16, bottom: 56, containLabel: true },
              tooltip: { trigger: 'axis', valueFormatter: (value: number) => `${value.toFixed(1)}%` },
              xAxis: {
                type: 'category',
                data: qualityChartRows.map((run) => fmtDateTime(run.ran_at)),
                ...axisStyle(t),
                axisLabel: { color: t.muted, fontSize: 10, rotate: 35 },
              },
              yAxis: { type: 'value', min: 0, max: 100, ...axisStyle(t), axisLabel: { ...axisStyle(t).axisLabel, formatter: '{value}%' } },
              series: [{
                name: 'Kiểm tra đạt',
                type: 'line',
                smooth: false,
                showSymbol: true,
                symbolSize: 7,
                data: qualityChartRows.map((run) => run.n_checks ? (run.n_passed / run.n_checks) * 100 : null),
                lineStyle: { color: t.series1, width: 3 },
                itemStyle: { color: t.series1 },
                areaStyle: { color: t.series1, opacity: 0.12 },
              }],
            })}
          />
          {latestFailedChecks.length > 0 && (
            <div className="card-note warn">
              Lần đánh giá gần nhất có {fmtInt(latestFailedChecks.length)} kiểm tra chưa đạt: {latestFailedChecks.slice(0, 3).map((check) => check.check_name).join(', ')}
              {latestFailedChecks.length > 3 ? ', …' : ''}.
            </div>
          )}
          {latestFailedChecks.length === 0 && latestRun && <p className="card-note">Tất cả kiểm tra trong lần đánh giá gần nhất đều đạt.</p>}
        </section>
      </div>

      <section className="card">
        <header className="card-head">
          <div>
            <h2>Định nghĩa chỉ số và phạm vi dữ liệu hiện tại</h2>
            <p className="provenance">Các chỉ số lấy từ metadata và thống kê profile mới nhất trong PostgreSQL.</p>
          </div>
        </header>
        <ul className="overview-notes">
          <li>Tỷ lệ ô thiếu chỉ tính các trường có profile hiện tại ({fmtInt(profiledColumns)} trường).</li>
          <li>Số kiểm tra chưa đạt là số quy tắc quality thất bại; API chưa cung cấp tổng số bản ghi vi phạm.</li>
          <li>Điểm quality là tỷ lệ kiểm tra đạt, không phải tỷ lệ bản ghi đạt đồng thời mọi quy tắc.</li>
          <li>Độ mới dựa trên thời điểm hoàn tất ingestion, không dựa trên ngày báo cáo của nguồn.</li>
        </ul>
      </section>
    </div>
  );
}
