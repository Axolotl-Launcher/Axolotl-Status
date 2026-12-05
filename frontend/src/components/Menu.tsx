import { MoreHorizontal } from 'lucide-react'
import { useCallback, useEffect, useLayoutEffect, useRef, useState, type CSSProperties, type ReactNode } from 'react'
import { createPortal } from 'react-dom'
import { Button } from './Button'

export interface MenuAction {
  label: string
  icon?: ReactNode
  onSelect: () => void
  danger?: boolean
  hidden?: boolean
}

const GAP = 4
const MARGIN = 8

/**
 * Action menu anchored to its trigger.
 *
 * The panel is portalled out of the trigger's DOM and positioned with
 * `position: fixed`, so scroll containers (tables, cards) never clip it or grow
 * scrollbars. It opens below and right-aligned, flips above when there is more
 * room there, stays inside the viewport, and follows the trigger on scroll.
 */
export function ActionMenu({ actions, label = '更多操作' }: { actions: Array<MenuAction | 'sep'>; label?: string }) {
  const [open, setOpen] = useState(false)
  const [style, setStyle] = useState<CSSProperties>({ visibility: 'hidden' })
  const triggerRef = useRef<HTMLDivElement>(null)
  const menuRef = useRef<HTMLDivElement>(null)
  const visible = actions.filter((item) => item === 'sep' || !item.hidden)

  const close = useCallback((restoreFocus = false) => {
    setOpen(false)
    setStyle({ visibility: 'hidden' })
    if (restoreFocus) triggerRef.current?.querySelector('button')?.focus()
  }, [])

  const place = useCallback(() => {
    const trigger = triggerRef.current?.getBoundingClientRect()
    const menu = menuRef.current
    if (!trigger || !menu) return
    const vw = window.innerWidth
    const vh = window.innerHeight
    // Trigger scrolled out of view: the menu would point at nothing.
    if (trigger.bottom < 0 || trigger.top > vh || trigger.right < 0 || trigger.left > vw) {
      close()
      return
    }
    const width = menu.offsetWidth
    const height = menu.scrollHeight
    const below = vh - trigger.bottom - GAP - MARGIN
    const above = trigger.top - GAP - MARGIN
    const flip = height > below && above > below
    const room = Math.max(flip ? above : below, 120)
    const shown = Math.min(height, room)
    const top = flip ? trigger.top - GAP - shown : trigger.bottom + GAP
    const left = Math.min(Math.max(MARGIN, trigger.right - width), vw - width - MARGIN)
    setStyle({ position: 'fixed', top, left, maxHeight: room, overflowY: height > room ? 'auto' : undefined, transformOrigin: flip ? 'bottom right' : 'top right' })
  }, [close])

  useLayoutEffect(() => {
    if (open) place()
  }, [open, place])

  useEffect(() => {
    if (!open) return
    const onDown = (event: MouseEvent) => {
      const target = event.target as Node
      if (!triggerRef.current?.contains(target) && !menuRef.current?.contains(target)) close()
    }
    const onKey = (event: KeyboardEvent) => {
      if (event.key === 'Escape') close(true)
    }
    // Capture phase so scrolling any ancestor container repositions the menu.
    window.addEventListener('scroll', place, true)
    window.addEventListener('resize', place)
    document.addEventListener('mousedown', onDown)
    document.addEventListener('keydown', onKey)
    return () => {
      window.removeEventListener('scroll', place, true)
      window.removeEventListener('resize', place)
      document.removeEventListener('mousedown', onDown)
      document.removeEventListener('keydown', onKey)
    }
  }, [open, place, close])

  if (!visible.some((item) => item !== 'sep')) return null

  // Inside a modal <dialog> the panel must stay in the dialog's top layer.
  const host = triggerRef.current?.closest('dialog[open]') ?? document.body

  return (
    <div ref={triggerRef} style={{ display: 'inline-flex' }}>
      <Button iconOnly icon={<MoreHorizontal />} aria-label={label} aria-haspopup="menu" aria-expanded={open} onClick={() => (open ? close() : setOpen(true))} />
      {open &&
        createPortal(
          <div ref={menuRef} className="menu menu-floating" role="menu" style={style}>
            {visible.map((item, index) =>
              item === 'sep' ? (
                <div key={`sep-${index}`} className="menu-sep" />
              ) : (
                <button
                  key={item.label}
                  type="button"
                  role="menuitem"
                  className={`menu-item ${item.danger ? 'is-danger' : ''}`}
                  onClick={() => {
                    close()
                    item.onSelect()
                  }}
                >
                  {item.icon}
                  {item.label}
                </button>
              ),
            )}
          </div>,
          host,
        )}
    </div>
  )
}
