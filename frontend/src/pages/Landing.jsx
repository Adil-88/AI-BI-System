import { Link } from 'react-router-dom'
import {
  BarChart3,
  ShoppingCart,
  Sparkles,
  PackagePlus,
  UserCog,
  Receipt,
  ArrowRight,
  ArrowDown,
} from 'lucide-react'
import BrandTexture from '../components/marketing/BrandTexture'
import dashboardPreview from '../assets/dashboard-preview.png'

// Ribbon + tint-wash tones mirror Dashboard.jsx's STAT_TONE_STYLES treatment
// (the left-edge color bar + a light tone-tinted card background) so these
// cards read as the same design system as the dashboard the visitor is
// about to log into, not a separate marketing template. Accent is reserved
// for the one flagship feature (AI assistant); brand covers the rest, so
// the amber accent color stays a purposeful highlight rather than the
// page's dominant color.
const FEATURES = [
  {
    icon: ShoppingCart,
    title: 'Sales & inventory management',
    description: 'Track products, stock levels, and sales in real time from one place.',
    tone: 'brand',
  },
  {
    icon: Sparkles,
    title: 'AI assistant',
    description: 'Ask questions and get things done in plain language, backed by your live data.',
    tone: 'accent',
  },
  {
    icon: PackagePlus,
    title: 'Purchase order tracking',
    description: 'Manage suppliers, reorder stock, and track payables as orders come in.',
    tone: 'brand',
  },
  {
    icon: BarChart3,
    title: 'Financial reports',
    description: 'See revenue, expenses, and receivables with reports built for quick decisions.',
    tone: 'brand',
  },
  {
    icon: UserCog,
    title: 'Role-based access',
    description: 'Give each team member exactly the access their role needs, nothing more.',
    tone: 'brand',
  },
  {
    icon: Receipt,
    title: 'Invoicing',
    description: 'Generate clean, professional invoices straight from every sale.',
    tone: 'brand',
  },
]

const TONE_STYLES = {
  accent: { ribbon: 'bg-accent-500', wash: 'bg-accent-50/60', icon: 'text-accent-600' },
  brand: { ribbon: 'bg-brand-500', wash: 'bg-brand-50/60', icon: 'text-brand-700' },
}

export default function Landing() {
  return (
    <div className="min-h-screen bg-white">
      {/* Nav - navy, matching the sidebar's own brand-panel color. The logo
          here is not a link, deliberately: this page IS "/" already, so
          there's nowhere for a click on it to usefully lead. */}
      <header className="border-b border-white/10 bg-brand-950">
        <div className="mx-auto flex max-w-6xl items-center justify-between px-6 py-4">
          <div className="flex items-center gap-2.5">
            <div className="flex h-9 w-9 items-center justify-center rounded-lg bg-accent-500/15 ring-1 ring-inset ring-accent-500/40">
              <BarChart3 size={18} className="text-accent-400" strokeWidth={2.25} />
            </div>
            <span className="text-lg font-bold tracking-tight text-white">Pulse</span>
          </div>
          <Link
            to="/login"
            className="rounded-lg bg-accent-600 px-4 py-2 text-sm font-semibold text-white transition-colors hover:bg-accent-700"
          >
            Login
          </Link>
        </div>
      </header>

      {/* Hero - two columns: copy on the left, a navy panel on the right
          carrying the screenshot placeholder. The navy panel is the page's
          one big structural gesture; everything else stays quiet around it. */}
      <section className="mx-auto max-w-6xl px-6 py-16 sm:py-20 lg:py-24">
        <div className="grid grid-cols-1 items-center gap-12 lg:grid-cols-[1.05fr_1fr] lg:gap-16">
          <div>
            <p className="text-xs font-semibold tracking-[0.14em] text-accent-600 uppercase">
              AI-enhanced business intelligence
            </p>
            <h1 className="mt-4 text-4xl leading-[1.08] font-black tracking-tight text-slate-900 text-balance sm:text-5xl">
              Every sale, every order, every number - <span className="text-accent-600">in one clear view</span>.
            </h1>
            <p className="mt-5 max-w-lg text-base leading-relaxed text-slate-600 sm:text-lg">
              Pulse brings sales, inventory, purchasing, and finances together for small and
              medium office supply businesses, with an AI assistant that helps you make sense of
              it all.
            </p>
            <div className="mt-8 flex flex-wrap items-center gap-x-6 gap-y-3">
              <Link
                to="/login"
                className="flex items-center gap-2 rounded-lg bg-accent-600 px-6 py-3 text-sm font-semibold text-white shadow-sm transition-colors hover:bg-accent-700"
              >
                Login to your dashboard
                <ArrowRight size={16} />
              </Link>
              <a
                href="#features"
                className="flex items-center gap-1.5 text-sm font-semibold text-brand-700 transition-colors hover:text-brand-800"
              >
                See what's inside
                <ArrowDown size={14} />
              </a>
            </div>
          </div>

          <div className="relative overflow-hidden rounded-3xl bg-brand-950 p-5 shadow-xl shadow-brand-950/20 sm:p-7">
            <BrandTexture />
            <div className="relative overflow-hidden rounded-2xl border border-slate-200 bg-white shadow-2xl">
              <div className="flex items-center gap-1.5 border-b border-slate-200 bg-slate-50 px-4 py-3">
                <span className="h-2.5 w-2.5 rounded-full bg-slate-300" />
                <span className="h-2.5 w-2.5 rounded-full bg-slate-300" />
                <span className="h-2.5 w-2.5 rounded-full bg-slate-300" />
              </div>
              <div className="aspect-[2855/1529] overflow-hidden bg-slate-50">
                <img
                  src={dashboardPreview}
                  alt="Pulse dashboard showing sales trend, top products, and upcoming due payments"
                  className="h-full w-full object-cover object-top"
                />
              </div>
            </div>
          </div>
        </div>
      </section>

      {/* Features */}
      <section id="features" className="border-y border-slate-200 bg-slate-50">
        <div className="mx-auto max-w-6xl px-6 py-20 sm:py-24">
          <div className="max-w-xl">
            <p className="text-xs font-semibold tracking-[0.14em] text-brand-700 uppercase">What's inside</p>
            <h2 className="mt-3 text-2xl font-black tracking-tight text-slate-900 text-balance sm:text-3xl">
              Everything you need, built in
            </h2>
            <p className="mt-3 text-sm leading-relaxed text-slate-500 sm:text-base">
              No bolt-ons or plug-ins required - it's all part of the same system.
            </p>
          </div>

          <div className="mt-12 grid grid-cols-1 gap-5 sm:grid-cols-2 lg:grid-cols-3">
            {FEATURES.map(({ icon: Icon, title, description, tone }) => {
              const styles = TONE_STYLES[tone]
              return (
                <div
                  key={title}
                  className={`relative overflow-hidden rounded-2xl border border-slate-200 ${styles.wash} p-6 shadow-sm`}
                >
                  <span className={`absolute inset-y-0 left-0 w-1.5 ${styles.ribbon}`} aria-hidden="true" />
                  <Icon size={20} className={styles.icon} strokeWidth={2.25} />
                  <h3 className="mt-4 text-sm font-semibold text-slate-900">{title}</h3>
                  <p className="mt-1.5 text-sm leading-relaxed text-slate-600">{description}</p>
                </div>
              )
            })}
          </div>
        </div>
      </section>

      {/* CTA band - the page's other structural gesture, deliberately bold:
          navy background, white text, one amber button. */}
      <section className="relative overflow-hidden bg-brand-950">
        <BrandTexture />
        <div className="relative mx-auto max-w-3xl px-6 py-16 text-center sm:py-20">
          <h2 className="text-2xl font-black tracking-tight text-white text-balance sm:text-3xl">
            Your dashboard is one login away.
          </h2>
          <p className="mx-auto mt-3 max-w-md text-sm leading-relaxed text-brand-300 sm:text-base">
            Sign in to see today's sales, stock levels, and what needs your attention.
          </p>
          <div className="mt-8 flex items-center justify-center">
            <Link
              to="/login"
              className="flex items-center gap-2 rounded-lg bg-accent-600 px-6 py-3 text-sm font-semibold text-white shadow-sm transition-colors hover:bg-accent-700"
            >
              Login to your dashboard
              <ArrowRight size={16} />
            </Link>
          </div>
        </div>
      </section>

      {/* Footer */}
      <footer className="px-6 py-8">
        <p className="text-center text-xs text-slate-400">
          &copy; {new Date().getFullYear()} Pulse. Internal use only.
        </p>
      </footer>
    </div>
  )
}
