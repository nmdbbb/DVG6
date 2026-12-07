import { useCan } from '../../lib/permissions';

/** Trạng thái trống của một khối kết quả: nói rõ kết quả nào đang thiếu và nó đến từ notebook phân tích. */
export function EmptyResult({ what, notebook }: { what: string; notebook: string }) {
  const technical = useCan('technicalNames');
  return (
    <p className="muted card-empty">
      Chưa có {what}. Kết quả này do các notebook phân tích tạo ra ({notebook}); khi người phụ trách phân tích bàn giao
      và kết quả được nạp vào hệ thống, nó sẽ hiện ở đây.
      {technical && (
        <>
          {' '}
          Nạp bằng <code>make load-analysis</code> (xem <code>docs/analysis_results_contract.md</code>).
        </>
      )}
    </p>
  );
}
