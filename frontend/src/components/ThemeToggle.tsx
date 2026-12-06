import { Monitor, Moon, Sun } from 'lucide-react'
import { useTheme, type ThemePreference } from '../lib/theme'

const META: Record<ThemePreference, { label: string; next: string }> = {
  system: { label: '跟随系统', next: '浅色' },
  light: { label: '浅色模式', next: '深色' },
  dark: { label: '深色模式', next: '跟随系统' },
}

export function ThemeToggle({ className = 'btn btn-ghost btn-sm btn-icon' }: { className?: string }) {
  const { preference, cycle } = useTheme()
  const meta = META[preference]
  const title = `外观：${meta.label}（点击切换为${meta.next}）`
  const icon = preference === 'light' ? <Sun aria-hidden /> : preference === 'dark' ? <Moon aria-hidden /> : <Monitor aria-hidden />

  return (
    <button type="button" className={className} onClick={cycle} title={title} aria-label={title}>
      {icon}
    </button>
  )
}
