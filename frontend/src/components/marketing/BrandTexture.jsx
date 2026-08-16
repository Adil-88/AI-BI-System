// Decorative dot-grid + amber/navy glow, meant to sit inside a
// `relative overflow-hidden` container with a dark (bg-brand-950) surface.
// Reused identically across the landing hero panel, the landing CTA band,
// and the login page's brand panel so the same signature texture ties
// every navy surface in the marketing chrome together, rather than each
// section inventing its own decoration.
export default function BrandTexture() {
  return (
    <div aria-hidden="true" className="pointer-events-none absolute inset-0 overflow-hidden">
      <div className="absolute -top-24 left-1/2 h-80 w-80 -translate-x-1/2 rounded-full bg-accent-500/20 blur-3xl" />
      <div className="absolute -right-20 -bottom-32 h-72 w-72 rounded-full bg-brand-500/30 blur-3xl" />
      <div
        className="absolute inset-0 opacity-[0.18]"
        style={{
          backgroundImage: 'radial-gradient(rgba(255,255,255,0.7) 1px, transparent 1px)',
          backgroundSize: '24px 24px',
          maskImage: 'radial-gradient(ellipse 60% 55% at 50% 40%, black, transparent)',
          WebkitMaskImage: 'radial-gradient(ellipse 60% 55% at 50% 40%, black, transparent)',
        }}
      />
    </div>
  )
}
