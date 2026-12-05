import { X } from 'lucide-react'
import { useEffect, useRef, useState, type FormEvent, type ReactNode } from 'react'
import { errorMessage } from '../api/client'
import { Button } from './Button'

interface DialogProps {
  open: boolean
  onClose: () => void
  title: string
  description?: ReactNode
  children?: ReactNode
  footer?: ReactNode
  size?: 'md' | 'lg'
  /** When set the body becomes a form; Enter submits. */
  onSubmit?: (event: FormEvent<HTMLFormElement>) => void
}

/** Native <dialog> so focus trapping, Escape and the top layer come from the browser. */
export function Dialog({ open, onClose, title, description, children, footer, size = 'md', onSubmit }: DialogProps) {
  const ref = useRef<HTMLDialogElement>(null)

  useEffect(() => {
    const node = ref.current
    if (!node) return
    if (open && !node.open) node.showModal()
    if (!open && node.open) node.close()
  }, [open])

  const content = (
    <>
      <div className="dialog-header">
        <div>
          <h2 className="dialog-title">{title}</h2>
          {description && <p className="dialog-desc">{description}</p>}
        </div>
        <Button variant="ghost" size="sm" iconOnly icon={<X />} aria-label="关闭" onClick={onClose} />
      </div>
      {children && <div className="dialog-body">{children}</div>}
      {footer && <div className="dialog-footer">{footer}</div>}
    </>
  )

  return (
    <dialog
      ref={ref}
      className={`dialog ${size === 'lg' ? 'dialog-lg' : ''}`}
      onCancel={(event) => {
        event.preventDefault()
        onClose()
      }}
      onClick={(event) => {
        if (event.target === ref.current) onClose()
      }}
    >
      {open &&
        (onSubmit ? (
          <form
            style={{ display: 'contents' }}
            onSubmit={(event) => {
              event.preventDefault()
              onSubmit(event)
            }}
          >
            {content}
          </form>
        ) : (
          content
        ))}
    </dialog>
  )
}

interface ConfirmDialogProps {
  open: boolean
  onClose: () => void
  onConfirm: () => Promise<unknown> | void
  title: string
  description?: ReactNode
  confirmLabel?: string
  danger?: boolean
}

export function ConfirmDialog({ open, onClose, onConfirm, title, description, confirmLabel = '确认', danger }: ConfirmDialogProps) {
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState<string | null>(null)

  const close = () => {
    setError(null)
    onClose()
  }

  const confirm = async () => {
    setBusy(true)
    setError(null)
    try {
      await onConfirm()
      close()
    } catch (err) {
      setError(errorMessage(err))
    } finally {
      setBusy(false)
    }
  }

  return (
    <Dialog
      open={open}
      onClose={close}
      title={title}
      description={description}
      footer={
        <>
          <Button onClick={close}>取消</Button>
          <Button variant={danger ? 'danger' : 'primary'} loading={busy} onClick={confirm} autoFocus>
            {confirmLabel}
          </Button>
        </>
      }
    >
      {error && <div className="form-error">{error}</div>}
    </Dialog>
  )
}
