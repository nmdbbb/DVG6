import { useState } from 'react';
import { apiGet } from '../../api/client';
import type { components } from '../../api/schema';
import { fmtDay, OUTCOME_LABEL, valueLabel } from '../../lib/exploreLabels';
import { symptomLabel } from '../../lib/symptom_vi';
import { useApi } from '../../lib/useApi';

type Summary = components['schemas']['Report'];
type Vaccine = components['schemas']['VaccineRecord'];

const MISSING = 'Không ghi nhận';
const UNKNOWN_CODES = new Set(['UNK', 'UNKNOWN', 'UNSPECIFIED', 'U', 'NA', 'N/A']);
const RECOVERY: Record<string, string> = { Y: 'Có', N: 'Chưa hồi phục', U: 'Không rõ' };
const ROUTE: Record<string, string> = { IM: 'Tiêm bắp', SC: 'Tiêm dưới da', ID: 'Tiêm trong da', PO: 'Đường uống', NAS: 'Đường mũi' };
const SITE: Record<string, string> = { LA: 'Cánh tay trái', RA: 'Cánh tay phải', LT: 'Đùi trái', RT: 'Đùi phải' };

function sourceValue(value?: string | null, labels?: Record<string, string>) {
  const code = value?.toUpperCase();
  if (!code || UNKNOWN_CODES.has(code)) return MISSING;
  return labels && Object.prototype.hasOwnProperty.call(labels, code) ? `${labels[code]} (${value})` : value;
}

function VaccineTable({ rows }: { rows: Vaccine[] }) {
  if (!rows.length) return <p className="muted">{MISSING}</p>;
  return (
    <div className="surveillance-table-scroll">
      <table>
        <thead>
          <tr>{['Sản phẩm', 'Loại vắc xin', 'Nhà sản xuất', 'Mũi tiêm', 'Mã lô', 'Đường dùng', 'Vị trí'].map((label) =>
            <th key={label} scope="col">{label}</th>)}</tr>
        </thead>
        <tbody>{rows.map((vax, index) => (
          <tr key={index}>
            <th scope="row">{sourceValue(vax.product)}</th>
            <td>{sourceValue(vax.type)}</td>
            <td>{sourceValue(vax.manufacturer)}</td>
            <td>{sourceValue(vax.dose)}</td>
            <td>{sourceValue(vax.lot)}</td>
            <td>{sourceValue(vax.route, ROUTE)}</td>
            <td>{sourceValue(vax.site, SITE)}</td>
          </tr>
        ))}</tbody>
      </table>
    </div>
  );
}

function SourceDetails({ reportKey, report }: { reportKey: number; report?: Summary }) {
  const [attempt, setAttempt] = useState(0);
  const response = useApi(() => apiGet('/surveillance/reports/{report_key}', { path: { report_key: reportKey } }),
    `report-details:${reportKey}:${attempt}`);
  const data = response.data?.data;
  const recovered = data?.recovery_code?.toUpperCase();

  return (
    <div className="vaers-report-detail">
      {report && <><h3>Thông tin đã chuẩn hóa</h3>
      <dl>
        <dt>Tuổi được ghi nhận</dt><dd>{report.age_yrs ?? MISSING}</dd>
        <dt>Biến cố được ghi nhận</dt><dd>{report.symptoms.map(symptomLabel).join(', ') || MISSING}</dd>
        <dt>Ngày từ tiêm đến khởi phát trong báo cáo</dt><dd>{report.numdays != null && report.numdays >= 0 ? report.numdays : 'Không có mốc hợp lệ'}</dd>
        <dt>Kết cục có ghi nhận</dt><dd>{report.outcomes.map((o) => OUTCOME_LABEL[o]).join(', ') || 'Không có cờ kết cục được ghi nhận'}</dd>
      </dl></>}
      {response.loading ? <p role="status">Đang tải chi tiết nguồn VAERS…</p> :
        response.error ? <div>
          <p role="alert" className="error">{response.error}</p>
          <button type="button" className="btn-ghost" onClick={() => setAttempt((n) => n + 1)}>Tải lại chi tiết</button>
        </div> :
        data && (
          <>
            {!data.has_source_report && <p className="muted">Không tìm thấy bản ghi VAERSDATA tương ứng với phiên bản báo cáo trong kho.</p>}
            <h3>Thông tin tiêm chủng</h3>
            <p className="muted">Các dòng vắc xin được ghi cùng báo cáo VAERS {data.source_id}.</p>
            <VaccineTable rows={data.vaccines} />
            <h3>Thời điểm và diễn tiến</h3>
            <dl>
              <dt>Ngày tiêm ghi nhận</dt><dd>{data.vax_date ? fmtDay(data.vax_date) : MISSING}</dd>
              <dt>Ngày khởi phát ghi nhận</dt><dd>{data.onset_date ? fmtDay(data.onset_date) : MISSING}</dd>
              <dt>Tình trạng hồi phục</dt><dd>{recovered && RECOVERY[recovered] ? RECOVERY[recovered] : MISSING}</dd>
              <dt>Số ngày nhập viện</dt><dd>{data.hospdays ?? MISSING}</dd>
            </dl>
            <h3>Mô tả sự việc</h3>
            <p className="muted">Nội dung theo báo cáo VAERSDATA, giữ nguyên ngôn ngữ nguồn.</p>
            <p className="vaers-source-text">{data.narrative ?? MISSING}</p>
            <h3>Xét nghiệm ghi trong báo cáo</h3>
            <p className="vaers-source-text">{data.lab_data ?? MISSING}</p>
          </>
        )}
    </div>
  );
}

export function VaersReportDetails({ report }: { report: Summary }) {
  const [opened, setOpened] = useState(false);
  return (
    <details onToggle={(event) => { if (event.currentTarget.open) setOpened(true); }}>
      <summary>
        <strong>VAERS {report.report_key}</strong>
        <span>{fmtDay(report.recvdate)} · {valueLabel('age_group', report.age_group)} · {valueLabel('sex', report.sex)}</span>
      </summary>
      {opened && <SourceDetails reportKey={report.report_key} report={report} />}
    </details>
  );
}

export function VaersReportPreview({ reportKey }: { reportKey: number }) {
  const [opened, setOpened] = useState(false);
  return (
    <details onToggle={(event) => setOpened(event.currentTarget.open)}>
      <summary>VAERS {reportKey}</summary>
      {opened && <SourceDetails reportKey={reportKey} />}
    </details>
  );
}
