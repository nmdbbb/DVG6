import { useId, useState } from 'react';
import { Link, useLocation } from 'react-router-dom';
import { symptomLabel } from '../../lib/symptom_vi';
import { ChatPanel } from './ChatPanel';
import { CraftPanel } from './CraftPanel';

const MODES = [
  { value: 'lookup', label: 'Tra cứu nhanh' },
  { value: 'chat', label: 'Hỏi đáp VAERS' },
  { value: 'predict', label: 'Nghiên cứu · Dự đoán triệu chứng' },
] as const;

const SYMPTOMS = ['Pyrexia', 'Headache', 'Fatigue', 'Chills', 'Injection site pain'];

export function DoctorAssistant({ embedded = false }: { embedded?: boolean }) {
  const [mode, setMode] = useState<(typeof MODES)[number]['value']>('lookup');
  const id = useId();
  const { pathname, search } = useLocation();
  const currentFilters = pathname === '/doctor' || pathname === '/analysis' ? search : '';

  function symptomLink(symptom: string) {
    const params = new URLSearchParams(currentFilters);
    params.set('symptom', symptom);
    params.set('view', 'analysis');
    params.set('eda', 'A1');
    for (const key of ['co_symptom', 'onset_band', 'signal_id', 'signal_method']) params.delete(key);
    params.delete('page');
    return { pathname: '/doctor', search: params.toString() };
  }

  const exploreParams = new URLSearchParams(currentFilters);
  exploreParams.set('view', 'analysis');
  exploreParams.set('eda', 'A12');
  exploreParams.delete('page');

  return (
    <div className="doctor-assistant-tools">
      <label htmlFor={id}>Chức năng</label>
      <select id={id} className="assistant-mode-select" value={mode}
        onChange={(event) => {
          const selected = MODES.find(({ value }) => value === event.target.value);
          if (selected) setMode(selected.value);
        }}>
        {MODES.map(({ value, label }) => <option key={value} value={value}>{label}</option>)}
      </select>
      <div className="assistant-pane" hidden={mode !== 'lookup'}>
        <p className="muted">Mở thống kê VAERS của một triệu chứng thường gặp.</p>
        <ul className="assistant-links">
          {SYMPTOMS.map((symptom) => (
            <li key={symptom}><Link className="btn-ghost" to={symptomLink(symptom)}>{symptomLabel(symptom)}</Link></li>
          ))}
        </ul>
        <Link className="assistant-explore" to={{ pathname: '/doctor', search: exploreParams.toString() }}>Khám phá theo nhóm</Link>
      </div>
      <div className="assistant-pane assistant-chat-pane" hidden={mode !== 'chat'}>
        <small className="muted">Nêu phạm vi cần tra trong câu hỏi. Bộ lọc trên dashboard chưa áp dụng cho hỏi đáp.</small>
        <ChatPanel vaers compact={embedded} showDisclaimer={!embedded} />
      </div>
      <div className="assistant-pane" hidden={mode !== 'predict'}>
        <CraftPanel />
      </div>
    </div>
  );
}
