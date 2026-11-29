import { useState } from 'react';
import { PIPELINE_COMMANDS } from '../../lib/adminLabels';
import { Modal } from '../Modal';

/** Chỉ hiện các lệnh make để người vận hành tự chạy trong terminal. Trang web không bao giờ chạy lệnh. */
export function PipelineDialog({ onClose }: { onClose: () => void }) {
  const [copied, setCopied] = useState<string>();
  async function copy(cmd: string) {
    try {
      await navigator.clipboard.writeText(cmd);
      setCopied(cmd);
    } catch {
      setCopied(undefined); // trình duyệt chặn clipboard: người dùng vẫn chọn và sao chép tay được
    }
  }
  return (
    <Modal title="Chạy lại pipeline" onClose={onClose}>
      <p>
        <strong>Trang web không chạy lệnh nào.</strong> Mở terminal tại thư mục dự án (Docker Desktop đang chạy) rồi chạy theo thứ tự
        bạn cần:
      </p>
      <ul className="plain-list commands">
        {PIPELINE_COMMANDS.map((c) => (
          <li key={c.cmd}>
            <code>{c.cmd}</code>
            <button type="button" className="btn-ghost" onClick={() => copy(c.cmd)}>
              {copied === c.cmd ? 'Đã chép' : 'Chép'}
            </button>
            <span className="muted"> {c.note}</span>
          </li>
        ))}
      </ul>
      <p className="muted">
        Chạy từ đầu trên máy trống: <code>make all</code> (up, migrate, ingest, transform, quality). Sau khi chạy xong, tải lại trang này để thấy số liệu mới.
      </p>
    </Modal>
  );
}
