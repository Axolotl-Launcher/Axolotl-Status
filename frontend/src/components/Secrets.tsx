import { Check, Copy, KeyRound } from 'lucide-react'
import { useState, type InputHTMLAttributes, type ReactNode } from 'react'
import { Button } from './Button'

/** Value shown exactly once (push token, API token). Parent drops it after dismissal. */
export function CopyOnceField({ value, label, hint }: { value: string; label: string; hint?: ReactNode }) {
  const [copied, setCopied] = useState(false)
  const copy = async () => {
    await navigator.clipboard.writeText(value)
    setCopied(true)
    setTimeout(() => setCopied(false), 1800)
  }
  return (
    <div className="copy-once">
      <div className="row" style={{ fontSize: 13, fontWeight: 600, color: 'var(--warning-banner-text)' }}>
        <KeyRound size={15} aria-hidden />
        {label}
      </div>
      <div className="copy-once-row">
        <code className="mono">{value}</code>
        <Button icon={copied ? <Check /> : <Copy />} onClick={copy}>
          {copied ? '已复制' : '复制'}
        </Button>
      </div>
      <div className="field-hint" style={{ color: 'var(--warning-banner-text)' }}>
        {hint ?? '此值只显示这一次，关闭后无法再次查看，请立即复制并妥善保存。'}
      </div>
    </div>
  )
}

/** Write-only secret input: never prefilled, never echoed back. */
export function SecretInput(props: Omit<InputHTMLAttributes<HTMLInputElement>, 'type'>) {
  return <input {...props} type="password" className="input mono" autoComplete="new-password" spellCheck={false} />
}
