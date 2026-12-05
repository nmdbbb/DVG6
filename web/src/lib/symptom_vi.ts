// !!! CẦN BÁC SĨ RÀ SOÁT !!!
// Nhãn tiếng Việt cho 30 triệu chứng MedDRA nhiều báo cáo nhất (theo số báo cáo trong kho tại thời điểm viết).
// Bản dịch do lập trình viên soạn, CHƯA được người có chuyên môn y khoa kiểm tra: một số thuật ngữ MedDRA (Pain,
// Asthenia, Paraesthesia, Hypoaesthesia, Feeling abnormal...) không có tương đương tiếng Việt một-một.
// Khi bác sĩ đã rà soát và sửa xong, đổi SYMPTOM_VI_REVIEWED thành true (giao diện sẽ bỏ dòng cảnh báo).
// Giá trị gửi lên API luôn là tên MedDRA tiếng Anh (khóa của bảng này), không bao giờ là nhãn tiếng Việt.

export const SYMPTOM_VI_REVIEWED = false;

export const SYMPTOM_VI: Record<string, string> = {
  Headache: 'Đau đầu',
  Pyrexia: 'Sốt',
  Fatigue: 'Mệt mỏi',
  Chills: 'Ớn lạnh',
  Pain: 'Đau (không nêu vị trí)',
  Nausea: 'Buồn nôn',
  Dizziness: 'Chóng mặt',
  'Pain in extremity': 'Đau ở tay hoặc chân',
  'Injection site pain': 'Đau tại chỗ tiêm',
  Myalgia: 'Đau cơ',
  Arthralgia: 'Đau khớp',
  Dyspnoea: 'Khó thở',
  Rash: 'Phát ban',
  'Injection site erythema': 'Đỏ tại chỗ tiêm',
  Pruritus: 'Ngứa',
  Vomiting: 'Nôn',
  'COVID-19': 'Mắc COVID-19',
  'Injection site swelling': 'Sưng tại chỗ tiêm',
  Asthenia: 'Suy nhược',
  Diarrhoea: 'Tiêu chảy',
  'Injection site pruritus': 'Ngứa tại chỗ tiêm',
  Erythema: 'Ban đỏ',
  Hyperhidrosis: 'Ra nhiều mồ hôi',
  Paraesthesia: 'Dị cảm (tê, châm chích)',
  'SARS-CoV-2 test positive': 'Xét nghiệm SARS-CoV-2 dương tính',
  'Feeling abnormal': 'Cảm giác bất thường',
  Hypoaesthesia: 'Giảm cảm giác (tê)',
  'Chest pain': 'Đau ngực',
  Lymphadenopathy: 'Nổi hạch',
  Cough: 'Ho',
  Underdose: 'Thiếu liều',
};

/** Tên hiển thị: MedDRA tiếng Anh, kèm nhãn tiếng Việt nếu có. */
export function symptomLabel(name: string): string {
  const vi = SYMPTOM_VI[name];
  return vi ? `${name} — ${vi}` : name;
}

export function symptomDisplayName(name: string): string {
  return SYMPTOM_VI[name] ?? name;
}

const fold = (s: string) =>
  s
    .normalize('NFD')
    .replace(/\p{M}/gu, '')
    .replace(/đ/g, 'd')
    .toLowerCase();

/** Tên MedDRA có nhãn tiếng Việt chứa `query` (không phân biệt dấu/hoa thường); tìm phía server chỉ khớp tên tiếng Anh. */
export function searchSymptomVi(query: string): string[] {
  const q = fold(query.trim());
  if (!q) return [];
  return Object.entries(SYMPTOM_VI)
    .filter(([, vi]) => fold(vi).includes(q))
    .map(([name]) => name);
}
