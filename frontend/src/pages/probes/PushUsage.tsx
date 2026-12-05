import { CodeView } from '../../components/CodeView'

/** How an external job reports to a push probe. Any status other than "up" counts as down. */
export function PushUsage({ token }: { token: string }) {
  const url = `${window.location.origin}/api/push/${token}`
  return (
    <div className="stack stack-sm">
      <div className="field-label">上报示例</div>
      <CodeView source={`# 成功\ncurl -fsS "${url}?status=up&msg=OK&ping=120"\n\n# 失败（status 不是 up 都视为失败）\ncurl -fsS "${url}?status=down&msg=backup+failed"`} />
      <div className="field-hint">支持 GET 与 POST；参数 msg 为说明文字，ping 为延迟毫秒数。限流 20 次/秒。</div>
    </div>
  )
}
