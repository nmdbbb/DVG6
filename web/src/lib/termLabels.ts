// "Thuật ngữ" trong hai mô hình: mục MedDRA VAERS mã hóa cho báo cáo (cột SYMPTOM1–5), không chỉ là triệu chứng.
export const UC8_TERM_INFO =
  'Số thuật ngữ MedDRA khác nhau VAERS mã hóa cho báo cáo (SYMPTOM1–5): chủ yếu là triệu chứng, có thể kèm chẩn đoán, '
  + 'xét nghiệm, thủ thuật. Không tính thuật ngữ nêu thẳng kết cục (tử vong, nhập viện, ICU, cấp cứu, khuyết tật, '
  + 'đe dọa tính mạng, dị tật bẩm sinh).';

export const CLUSTER_TERM_INFO =
  'Thuật ngữ MedDRA mà VAERS mã hóa cho báo cáo (SYMPTOM1–5): triệu chứng, chẩn đoán, xét nghiệm… '
  + 'Mô hình chỉ dùng thuật ngữ đủ tần suất trong mẫu train, đã loại lỗi tiêm/sự cố sản phẩm và một số xét nghiệm, thủ thuật. '
  + 'Báo cáo cần ít nhất 2 thuật ngữ như vậy mới được phân cụm.';
