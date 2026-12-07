import { Fragment, useMemo, useState, type ReactNode } from 'react';

export interface Column<T> {
  key: string;
  header: string;
  render: (row: T) => ReactNode;
  numeric?: boolean;
  /** Có giá trị này thì cột sắp xếp được (bấm tiêu đề). */
  sortValue?: (row: T) => number | string | null;
}

interface Props<T> {
  rows: T[];
  columns: Column<T>[];
  rowKey: (row: T) => string;
  onRowClick?: (row: T) => void;
  selectedKey?: string;
  /** Render an inline detail row for the selected table row. */
  expandedRow?: (row: T) => ReactNode;
  empty?: string;
  /** Có giá trị này thì chia trang; không có thì hiện tất cả dòng. */
  pageSize?: number;
  /** Sắp xếp ban đầu theo `key` của cột. */
  defaultSort?: { key: string; dir: 'asc' | 'desc' };
}

type Sort = { key: string; dir: 'asc' | 'desc' };

function compare(a: number | string | null, b: number | string | null): number {
  if (a == null && b == null) return 0;
  if (a == null) return 1; // null luôn ở cuối
  if (b == null) return -1;
  return typeof a === 'number' && typeof b === 'number' ? a - b : String(a).localeCompare(String(b), 'vi');
}

export function DataTable<T>({
  rows,
  columns,
  rowKey,
  onRowClick,
  selectedKey,
  expandedRow,
  empty,
  pageSize,
  defaultSort,
}: Props<T>) {
  const [sort, setSort] = useState<Sort | undefined>(defaultSort);
  const [page, setPage] = useState(0);

  const sorted = useMemo(() => {
    const col = sort && columns.find((c) => c.key === sort.key);
    if (!sort || !col?.sortValue) return rows;
    const get = col.sortValue;
    const sign = sort.dir === 'asc' ? 1 : -1;
    return [...rows].sort((x, y) => sign * compare(get(x), get(y)));
  }, [rows, columns, sort]);

  if (!rows.length) return <p className="empty">{empty ?? 'Chưa có dữ liệu.'}</p>;

  const pages = pageSize ? Math.max(1, Math.ceil(sorted.length / pageSize)) : 1;
  const current = Math.min(page, pages - 1);
  const visible = pageSize ? sorted.slice(current * pageSize, (current + 1) * pageSize) : sorted;

  const toggle = (key: string) => {
    setPage(0);
    setSort((s) => (s?.key === key ? { key, dir: s.dir === 'asc' ? 'desc' : 'asc' } : { key, dir: 'desc' }));
  };

  return (
    <div className="table-wrap">
      <table>
        <thead>
          <tr>
            {columns.map((c) => {
              const active = sort?.key === c.key;
              return (
                <th
                  key={c.key}
                  className={c.numeric ? 'num' : undefined}
                  aria-sort={active ? (sort.dir === 'asc' ? 'ascending' : 'descending') : undefined}
                >
                  {c.sortValue ? (
                    <button type="button" className="th-sort" onClick={() => toggle(c.key)}>
                      {c.header}
                      <span aria-hidden="true">{active ? (sort.dir === 'asc' ? ' ▲' : ' ▼') : ' ↕'}</span>
                    </button>
                  ) : (
                    c.header
                  )}
                </th>
              );
            })}
          </tr>
        </thead>
        <tbody>
          {visible.map((row) => {
            const k = rowKey(row);
            return (
              <Fragment key={k}>
                <tr
                  className={[onRowClick ? 'clickable' : '', k === selectedKey ? 'selected' : ''].join(' ')}
                  onClick={onRowClick ? () => onRowClick(row) : undefined}
                  tabIndex={onRowClick ? 0 : undefined}
                  aria-expanded={expandedRow ? k === selectedKey : undefined}
                  onKeyDown={onRowClick ? (e) => {
                    if (e.key === 'Enter' || e.key === ' ') {
                      e.preventDefault();
                      onRowClick(row);
                    }
                  } : undefined}
                >
                  {columns.map((c) => (
                    <td key={c.key} className={c.numeric ? 'num' : undefined}>
                      {c.render(row)}
                    </td>
                  ))}
                </tr>
                {expandedRow && k === selectedKey && (
                  <tr className="expanded-detail-row"><td colSpan={columns.length}>{expandedRow(row)}</td></tr>
                )}
              </Fragment>
            );
          })}
        </tbody>
      </table>
      {pageSize && pages > 1 && (
        <div className="pager">
          <button type="button" className="btn-ghost" disabled={current === 0} onClick={() => setPage(current - 1)}>
            ‹ Trước
          </button>
          <span>
            Trang {current + 1}/{pages} · {sorted.length} dòng
          </span>
          <button
            type="button"
            className="btn-ghost"
            disabled={current >= pages - 1}
            onClick={() => setPage(current + 1)}
          >
            Sau ›
          </button>
        </div>
      )}
    </div>
  );
}
