import { Compass } from 'lucide-react'
import { Link } from 'react-router'
import { Topbar } from '../components/AppShell'
import { EmptyState } from '../components/States'

export function NotFoundPage() {
  return (
    <>
      <Topbar title="页面不存在" />
      <div className="content">
        <div className="card">
          <EmptyState
            icon={<Compass />}
            title="找不到这个页面"
            description="链接可能已失效，或者对应的对象已被删除。"
            action={
              <Link className="btn" to="/app">
                返回总览
              </Link>
            }
          />
        </div>
      </div>
    </>
  )
}
