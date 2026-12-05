/** Product logo (frontend/public/logo.png). Decorative: the product name is always shown next to it. */
export function BrandLogo({ size = 28, className = '' }: { size?: number; className?: string }) {
  return <img className={`brand-logo ${className}`} src={`${import.meta.env.BASE_URL}logo.png`} width={size} height={size} alt="" aria-hidden draggable={false} />
}

/** "Powered by" footer line shared by every public page. */
export function PoweredBy() {
  return (
    <span className="pub-powered">
      Powered by
      <BrandLogo size={16} />
      <b>Axolotl Status</b>
    </span>
  )
}
