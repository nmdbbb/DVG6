// Nhãn tiếng Việt cho trợ lý chat: tên công cụ nói bằng lời thường, câu hỏi mẫu theo vai trò.
import type { Role } from '../api/client';

/** Công cụ nói bằng lời thường (mục "Dữ liệu đã dùng"); không lộ tên bảng. */
export const TOOL_LABEL: Record<string, string> = {
  get_symptom_profile: 'Hồ sơ một triệu chứng (mức độ nghiêm trọng, thời gian khởi phát, triệu chứng đi cùng)',
  get_symptom_frequency: 'Triệu chứng được báo cáo nhiều nhất theo hãng vắc xin',
  get_onset: 'Thời gian khởi phát của các triệu chứng hàng đầu',
  get_outcomes: 'Kết cục (nhập viện, cấp cứu, …) của các triệu chứng hàng đầu',
  get_cooccurrence: 'Các cặp triệu chứng hay được báo cáo cùng nhau',
  get_symptom_by_group: 'Mức phổ biến của triệu chứng theo hai nhóm',
  get_explore_summary: 'Tổng quan số báo cáo trong kỳ',
  list_dimension_values: 'Danh sách giá trị (triệu chứng, hãng, nhóm tuổi, …)',
  get_association_results: 'Kết quả phân tích thống kê đã có',
  get_admin_summary: 'Tóm tắt vận hành dữ liệu',
  get_recent_batches: 'Các lô nạp dữ liệu gần nhất',
  get_quality_checks: 'Kết quả kiểm tra chất lượng dữ liệu',
  get_change_drivers: 'Vì sao số báo cáo thay đổi giữa hai kỳ',
  get_model_shift: 'Độ lệch phân phối của mô hình dự báo',
};

export const toolLabel = (name: string): string => TOOL_LABEL[name] ?? 'Tra cứu dữ liệu';

export const EXAMPLES: Record<Role, string[]> = {
  doctor: [
    'Sau tiêm Moderna, đau đầu thường xuất hiện sau mấy ngày?',
    'Bao nhiêu % báo cáo sốt có nhập viện?',
    'Những triệu chứng nào hay đi cùng với đau đầu?',
    'Triệu chứng nào được báo cáo nhiều nhất sau tiêm Pfizer?',
  ],
  admin: [
    'Lô nạp gần nhất có lỗi gì?',
    'Nhóm tuổi nào làm số báo cáo giảm nhiều nhất giữa hai nửa năm 2021?',
    'Có check chất lượng nào không đạt không?',
    'Mô hình đang chạy có cảnh báo lệch phân phối không?',
  ],
};

export const CHAT_DISCLAIMER =
  'Số liệu từ báo cáo tự nguyện gửi tới VAERS (Hoa Kỳ). Dùng để tham khảo xu hướng, không phải tỷ lệ mắc và không thay thế chẩn đoán lâm sàng.';
