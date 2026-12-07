import { ChatPanel } from '../components/chat/ChatPanel';
import { DoctorAssistant } from '../components/chat/DoctorAssistant';
import { useAuth } from '../lib/auth';

export function Chat() {
  const { session } = useAuth();
  if (session?.role === 'doctor') {
    return <div className="chat-page"><h1>Trợ lý AI</h1><DoctorAssistant /></div>;
  }
  return (
    <div className="chat-page">
      <header>
        <h1>Trợ lý hỏi đáp dữ liệu</h1>
        <p className="muted">
          Hỏi bằng tiếng Việt về số liệu báo cáo VAERS (nhận trong năm 2021). Trợ lý chỉ gọi các truy vấn có sẵn của hệ thống,
          không tự viết truy vấn. Hội thoại chỉ nằm trên trình duyệt này và mất khi tải lại trang.
        </p>
      </header>
      <ChatPanel />
    </div>
  );
}
