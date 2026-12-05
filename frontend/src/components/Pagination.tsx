import { ChevronLeft, ChevronRight } from 'lucide-react'
import { Button } from './Button'

/** Page-number pager for `{results, page, page_size, total}` lists. */
export function Pagination({ page, pageSize, total, onChange }: { page: number; pageSize: number; total: number; onChange: (page: number) => void }) {
  const pages = Math.max(1, Math.ceil(total / pageSize))
  const from = total === 0 ? 0 : (page - 1) * pageSize + 1
  const to = Math.min(total, page * pageSize)
  return (
    <div className="table-footer">
      <span className="tabular">
        {from}–{to} / 共 {total} 条
      </span>
      <div className="pager">
        <Button size="sm" iconOnly icon={<ChevronLeft />} aria-label="上一页" disabled={page <= 1} onClick={() => onChange(page - 1)} />
        <span className="tabular">
          {page} / {pages}
        </span>
        <Button size="sm" iconOnly icon={<ChevronRight />} aria-label="下一页" disabled={page >= pages} onClick={() => onChange(page + 1)} />
      </div>
    </div>
  )
}

/** Keyset "load older" control; the cursor itself stays opaque. */
export function CursorPager({ hasMore, loading, onMore, count }: { hasMore: boolean; loading: boolean; onMore: () => void; count: number }) {
  return (
    <div className="table-footer">
      <span className="tabular">已加载 {count} 条</span>
      {hasMore ? (
        <Button size="sm" loading={loading} onClick={onMore}>
          加载更早记录
        </Button>
      ) : (
        <span className="faint">没有更早的记录</span>
      )}
    </div>
  )
}
