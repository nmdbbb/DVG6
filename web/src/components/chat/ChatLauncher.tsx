import { useState } from 'react';
import { ChatPanel } from './ChatPanel';

/** Nút chat nhỏ ở góc dưới phải. Khung chat luôn được dựng (chỉ ẩn) để lịch sử không mất khi đóng/mở. */
export function ChatLauncher() {
  const [open, setOpen] = useState(false);
  return (
    <div className="chat-launcher">
      <section className="chat-drawer" hidden={!open} aria-label="Trợ lý hỏi đáp dữ liệu">
        <header className="chat-drawer-head">
          <strong>Trợ lý hỏi đáp</strong>
          <button type="button" className="btn-ghost" onClick={() => setOpen(false)} aria-label="Đóng trợ lý">
            ✕
          </button>
        </header>
        <ChatPanel compact />
      </section>
      <button type="button" className="btn-primary chat-fab" aria-expanded={open} onClick={() => setOpen((o) => !o)}>
        {open ? 'Thu gọn trợ lý' : 'Hỏi trợ lý'}
      </button>
    </div>
  );
}
