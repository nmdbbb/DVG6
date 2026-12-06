// Nhãn tiếng Việt cho giá trị hiển thị. Giá trị gửi lên API luôn là giá trị gốc (UNKNOWN vẫn chọn được).
import type { Outcome } from './exploreFilters';

export const OUTCOME_LABEL: Record<Outcome, string> = {
  hospitalized: 'Nhập viện',
  er_visit: 'Cấp cứu',
  life_threatening: 'Đe dọa tính mạng',
  disability: 'Khuyết tật',
  death: 'Tử vong',
};

export const DIM_LABEL: Record<string, string> = {
  product: 'Sản phẩm vắc xin',
  manufacturer: 'Hãng',
  vaccine_type: 'Loại vắc xin',
  lot: 'Mã lô',
  state_code: 'Bang hoặc lãnh thổ',
  dose_series: 'Mũi tiêm',
  age_group: 'Nhóm tuổi',
  sex: 'Giới tính',
  report_year: 'Năm nhận báo cáo',
  symptom: 'Triệu chứng',
  outcome: 'Kết cục',
};

const SEX: Record<string, string> = { F: 'Nữ (F)', M: 'Nam (M)' };

const STATES: Record<string, string> = {
  AL: 'Alabama', AK: 'Alaska', AZ: 'Arizona', AR: 'Arkansas',
  CA: 'California', CO: 'Colorado', CT: 'Connecticut', DE: 'Delaware',
  DC: 'Washington, DC', FL: 'Florida', GA: 'Georgia', HI: 'Hawaii',
  ID: 'Idaho', IL: 'Illinois', IN: 'Indiana', IA: 'Iowa',
  KS: 'Kansas', KY: 'Kentucky', LA: 'Louisiana', ME: 'Maine',
  MD: 'Maryland', MA: 'Massachusetts', MI: 'Michigan', MN: 'Minnesota',
  MS: 'Mississippi', MO: 'Missouri', MT: 'Montana', NE: 'Nebraska',
  NV: 'Nevada', NH: 'New Hampshire', NJ: 'New Jersey', NM: 'New Mexico',
  NY: 'New York', NC: 'North Carolina', ND: 'North Dakota', OH: 'Ohio',
  OK: 'Oklahoma', OR: 'Oregon', PA: 'Pennsylvania', RI: 'Rhode Island',
  SC: 'South Carolina', SD: 'South Dakota', TN: 'Tennessee', TX: 'Texas',
  UT: 'Utah', VT: 'Vermont', VA: 'Virginia', WA: 'Washington',
  WV: 'West Virginia', WI: 'Wisconsin', WY: 'Wyoming', AS: 'American Samoa',
  GU: 'Guam', MP: 'Northern Mariana Islands', PR: 'Puerto Rico', VI: 'U.S. Virgin Islands',
};

const productNames: Record<string, string> = {
  JANSSEN: 'Janssen', MODERNA: 'Moderna', 'PFIZER-BIONTECH': 'Pfizer-BioNTech',
  UNKNOWN: 'COVID-19 · Không rõ sản phẩm',
};

export function valueLabel(dim: string, value: string): string {
  if (value === '(Other)') return 'Nhóm khác';
  if (value === 'UNKNOWN') return 'Không rõ (UNKNOWN)';
  if (value === 'UNKNOWN / UNSPECIFIED') return 'Không rõ / không xác định';
  if (dim === 'product') {
    const covid19 = /^COVID19 \(COVID19 \(([^()]+)\)\)$/i.exec(value)?.[1];
    if (covid19) return productNames[covid19.toUpperCase()] ?? `COVID-19 · ${covid19}`;
  }
  if (dim === 'state_code' && STATES[value]) return `${value} · ${STATES[value]}`;
  if (dim === 'sex') return SEX[value] ?? value;
  if (dim === 'dose_series' && /^\d+$/.test(value)) return `Mũi ${value}`;
  return value;
}

const d2 = (n: number) => String(n).padStart(2, '0');

/** "2021-07-01" -> "01/07" hoặc "01/07/2021" */
function dm(iso: string, withYear: boolean): string {
  const [y, m, d] = iso.split('-').map(Number);
  return `${d2(d)}/${d2(m)}${withYear ? `/${y}` : ''}`;
}

/** "01/07–31/12/2021"; khác năm thì ghi năm ở cả hai đầu. */
export function fmtRange(start: string, end: string): string {
  const same = start.slice(0, 4) === end.slice(0, 4);
  return `${dm(start, !same)}–${dm(end, true)}`;
}

/** "2021-07-01" -> "01/07/2021" */
export const fmtDay = (iso: string) => dm(iso, true);

/** Số tháng "7" từ "2021-07-01". */
export const monthNum = (iso: string) => Number(iso.split('-')[1]);

/** Tóm tắt bộ lọc đang áp (không gồm ngày, vì kỳ đã ghi ở tiêu đề trang). Rỗng = chưa lọc. */
export function describeFilters(f: {
  manufacturer?: string;
  product?: string;
  age_group?: string;
  sex?: string;
  symptom?: string;
  outcome?: Outcome;
}): string[] {
  const out: string[] = [];
  if (f.manufacturer) out.push(`Hãng ${valueLabel('manufacturer', f.manufacturer)}`);
  if (f.product) out.push(`Sản phẩm ${valueLabel('product', f.product)}`);
  if (f.age_group) out.push(`Nhóm tuổi ${valueLabel('age_group', f.age_group)}`);
  if (f.sex) out.push(`Giới tính ${valueLabel('sex', f.sex)}`);
  if (f.symptom) out.push(`Triệu chứng ${f.symptom}`);
  if (f.outcome) out.push(`Kết cục ${OUTCOME_LABEL[f.outcome]}`);
  return out;
}

/** Nhãn tháng "07/2021" từ "2021-07-01". */
export function fmtMonth(iso: string): string {
  const [y, m] = iso.split('-').map(Number);
  return `${d2(m)}/${y}`;
}

/** Số phần trăm đã ở thang 0–100 (API trả sẵn). */
export const fmtPctPts = (v: number | null | undefined, digits = 1): string =>
  v == null ? '—' : `${v.toFixed(digits).replace('.', ',')}%`;
