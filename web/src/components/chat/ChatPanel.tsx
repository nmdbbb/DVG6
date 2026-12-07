import { type KeyboardEvent, useEffect, useId, useRef, useState } from 'react';
import { ApiError, apiPost, type PostResponse, type Role } from '../../api/client';
import { useAuth } from '../../lib/auth';
import { CHAT_DISCLAIMER, EXAMPLES, toolLabel } from '../../lib/chatLabels';
import { fmtAsOf, fmtInt } from '../../lib/format';

type ToolCall = PostResponse<'/chat'>['data']['tool_calls'][number];

interface Turn {
  role: 'user' | 'assistant';
  content: string;
  tools?: ToolCall[];
}

function UsedData({ tools, role }: { tools: ToolCall[]; role: Role }) {
  if (tools.length === 0) return null;
  return (
    <details className="chat-used">
      <summary>Dữ liệu đã dùng ({tools.length})</summary>
      <ul>
        {tools.map((t, i) => (
          <li key={`${t.name}-${i}`}>
            <strong>{toolLabel(t.name)}</strong>
            <span className="muted">
              {' · '}n = {fmtInt(t.n)}
              {' · '}dữ liệu nạp lúc {fmtAsOf(t.as_of)}
              {role === 'admin' && t.source ? ` · nguồn ${t.source}` : ''}
            </span>
            {role === 'admin' && Object.keys(t.args).length > 0 && (
              <code className="chat-args">{JSON.stringify(t.args)}</code>
            )}
          </li>
        ))}
      </ul>
    </details>
  );
}

/** Khung chat dùng chung cho trang /chat và cột trợ lý ở /doctor. Lịch sử chỉ nằm trong state (mất khi tải lại trang). */
export function ChatPanel({ compact = false, showDisclaimer = true, vaers = false }: { compact?: boolean; showDisclaimer?: boolean; vaers?: boolean }) {
  const { session } = useAuth();
  const role: Role = session?.role ?? 'doctor';
  const [turns, setTurns] = useState<Turn[]>([]);
  const [draft, setDraft] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string>();
  const inputId = useId();
  const logRef = useRef<HTMLDivElement>(null);
  const alive = useRef(true);

  useEffect(() => {
    alive.current = true;
    return () => {
      alive.current = false;
    };
  }, []);
  useEffect(() => {
    const log = logRef.current;
    if (log && turns.length) log.scrollTop = log.scrollHeight;
  }, [turns, busy]);

  async function send(text: string) {
    const content = text.trim();
    if (!content || busy) return;
    const next: Turn[] = [...turns, { role: 'user', content }];
    setTurns(next);
    setDraft('');
    setError(undefined);
    setBusy(true);
    try {
      const res = await apiPost(vaers ? '/chat/vaers' : '/chat', { messages: next.map(({ role: r, content: c }) => ({ role: r, content: c })) });
      if (alive.current) setTurns([...next, { role: 'assistant', content: res.data.answer, tools: res.data.tool_calls }]);
    } catch (e) {
      const msg =
        e instanceof ApiError && e.status === 422
          ? 'Hội thoại quá dài hoặc không hợp lệ. Hãy bấm “Xóa hội thoại” rồi hỏi lại.'
          : e instanceof Error
            ? e.message
            : 'Không gửi được câu hỏi.';
      if (alive.current) setError(msg);
    } finally {
      if (alive.current) setBusy(false);
    }
  }

  function onKeyDown(e: KeyboardEvent<HTMLTextAreaElement>) {
    if (e.key === 'Enter' && !e.shiftKey && !e.nativeEvent.isComposing) {
      e.preventDefault();
      void send(draft);
    }
  }

  const clear = () => {
    setTurns([]);
    setError(undefined);
    setDraft('');
  };

  return (
    <div className={`chat-panel${compact ? ' chat-compact' : ''}`}>
      {showDisclaimer && (
        <div className="doctor-banner chat-banner" role="note">
          {CHAT_DISCLAIMER}
        </div>
      )}

      <div ref={logRef} className="chat-log" role="log" aria-live="polite" aria-label="Hội thoại với trợ lý">
        {turns.length === 0 && (
          <div className="chat-empty">
            <p className="muted">
              {vaers
                ? 'Hỏi về số liệu báo cáo VAERS. Ghi tên triệu chứng và bộ lọc trong từng câu.'
                : 'Hỏi về số liệu báo cáo VAERS. Trợ lý chỉ trả lời từ dữ liệu có sẵn, không chẩn đoán và không tư vấn điều trị.'}
            </p>
            <div className="chat-examples" role="group" aria-label="Câu hỏi mẫu">
              {EXAMPLES[role].map((q) => (
                <button key={q} type="button" className="btn-ghost" disabled={busy} onClick={() => void send(q)}>
                  {q}
                </button>
              ))}
            </div>
          </div>
        )}
        {turns.map((t, i) => (
          <div key={i} className={`chat-msg chat-${t.role}`}>
            <div className="chat-who">{t.role === 'user' ? 'Bạn' : 'Trợ lý'}</div>
            <div className="chat-text">{t.content}</div>
            {t.tools && <UsedData tools={t.tools} role={role} />}
          </div>
        ))}
        {busy && (
          <div className="chat-msg chat-assistant" role="status">
            <div className="chat-who">Trợ lý</div>
            <div className="chat-text chat-loading">
              <span className="chat-dots" aria-hidden="true">
                <i />
                <i />
                <i />
              </span>{' '}
              Đang tra cứu dữ liệu…
            </div>
          </div>
        )}
      </div>

      {error && (
        <p className="error" role="alert">
          {error}
        </p>
      )}

      <form
        className="chat-form"
        onSubmit={(e) => {
          e.preventDefault();
          void send(draft);
        }}
      >
        <label htmlFor={inputId}>Câu hỏi của bạn</label>
        <textarea
          id={inputId}
          value={draft}
          rows={compact ? 2 : 3}
          maxLength={2000}
          placeholder="Nhập câu hỏi. Enter để gửi, Shift+Enter xuống dòng."
          onChange={(e) => setDraft(e.target.value)}
          onKeyDown={onKeyDown}
        />
        <div className="chat-actions">
          <button type="button" className="btn-ghost" onClick={clear} disabled={busy || (turns.length === 0 && !error && !draft)}>
            Xóa hội thoại
          </button>
          <button type="submit" className="btn-primary" disabled={busy || !draft.trim()}>
            Gửi
          </button>
        </div>
      </form>
    </div>
  );
}
