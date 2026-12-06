import { ErrorBoundary } from '../ErrorBoundary';
import { UC8Live } from './UC8Live';

/** Tab "Kết cục nghiêm trọng": chấm điểm bằng mô hình logistic quản trị viên công bố, kèm giải thích. Không lọc theo ngày. */
export function SurveillanceAnalysis() {
  return <section aria-label="Kết cục nghiêm trọng">
    <ErrorBoundary title="Mô hình"><UC8Live /></ErrorBoundary>
  </section>;
}
