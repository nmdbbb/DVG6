import { type FormEvent, useState } from 'react';
import { apiPost, type PostResponse } from '../../api/client';
import { SYMPTOM_VI, symptomLabel } from '../../lib/symptom_vi';

function labelForDisplay(term: string) {
  const initial = term.charAt(0).toUpperCase() + term.slice(1);
  return symptomLabel(initial);
}

export function CraftPanel() {
  const [age, setAge] = useState('');
  const [sex, setSex] = useState<'F' | 'M' | 'U'>('U');
  const [vaccine, setVaccine] = useState<'Pfizer-BioNTech' | 'Moderna' | 'Janssen' | ''>('');
  const [dose, setDose] = useState('');
  const [history, setHistory] = useState('');
  const [result, setResult] = useState<PostResponse<'/craft/predict'>>();
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);

  async function predict(e: FormEvent) {
    e.preventDefault();
    if (busy || !vaccine) return;
    const observed = history.split('\n').map((line) =>
      line.split(',').map((term) => term.trim()).filter(Boolean).map((term) => {
        const translated = Object.entries(SYMPTOM_VI).find(([, vi]) =>
          vi.toLocaleLowerCase('vi') === term.toLocaleLowerCase('vi'),
        );
        return translated?.[0] ?? term;
      }),
    ).filter((stage) => stage.length > 0);
    setResult(undefined);
    if (!observed.length || observed.length > 8 || observed.some((stage) => stage.length > 16)) {
      setError('Nhập 1–8 giai đoạn, mỗi giai đoạn tối đa 16 triệu chứng.');
      return;
    }
    setBusy(true);
    setError('');
    try {
      setResult(await apiPost('/craft/predict', {
        age: age === '' ? null : Number(age), sex, vaccine, dose: dose === '' ? null : Number(dose), observed,
      }));
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Không gọi được MedGemma CRAFT.');
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="craft-panel" aria-label="MedGemma CRAFT">
      <p className="muted">MedGemma 1.5 4B · CRAFT</p>
      <form className="chat-form" onSubmit={(event) => void predict(event)}>
        <div className="craft-fields">
          <label>Tuổi
            <input type="number" min="0" max="120" step="any" value={age} onChange={(e) => setAge(e.target.value)} />
          </label>
          <label>Giới tính
            <select aria-label="Giới tính" value={sex} onChange={(e) => setSex(e.target.value as typeof sex)}>
              <option value="U">Chưa rõ</option><option value="F">Nữ</option><option value="M">Nam</option>
            </select>
          </label>
          <label>Vắc xin
            <select aria-label="Vắc xin" value={vaccine} onChange={(e) => setVaccine(e.target.value as typeof vaccine)}>
              <option value="" disabled>Chọn vắc xin</option><option>Pfizer-BioNTech</option><option>Moderna</option>
              <option>Janssen</option>
            </select>
          </label>
          <label>Liều
            <input type="number" min="1" max="20" value={dose} onChange={(e) => setDose(e.target.value)} />
          </label>
        </div>
        <label htmlFor="craft-history">Triệu chứng đã xuất hiện</label>
        <textarea id="craft-history" rows={4} required maxLength={4000} value={history}
          placeholder="VD: Chills, Dizziness" onChange={(e) => setHistory(e.target.value)} />
        <small className="muted">Dùng tên MedDRA. Cách nhau bằng dấu phẩy, mỗi dòng là một giai đoạn.</small>
        <button className="btn-primary" type="submit" disabled={busy || !vaccine || !history.trim()}>
          {busy ? 'Đang dự đoán…' : 'Dự đoán triệu chứng'}
        </button>
      </form>
      {error && <p className="error" role="alert">{error}</p>}
      {result && (
        <div aria-live="polite">
          <h3>Triệu chứng được xếp hạng</h3>
          <ol>{result.predictions.map((term) => <li key={term}>{labelForDisplay(term)}</li>)}</ol>
          <p className="muted">Kết quả nghiên cứu từ báo cáo CRAFT.</p>
        </div>
      )}
    </section>
  );
}
