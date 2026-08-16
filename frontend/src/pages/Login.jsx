import { useEffect, useState } from 'react'
import { Link, useLocation, useNavigate } from 'react-router-dom'
import { AlertCircle, BarChart3, Eye, EyeOff, Lock, Mail, ShoppingCart, Sparkles, UserCog } from 'lucide-react'
import { useAuth } from '../context/AuthContext'
import { SESSION_MESSAGE_KEY } from '../api/client'
import BrandTexture from '../components/marketing/BrandTexture'

// Reinforces the same real features Landing.jsx's own feature grid lists -
// three, not all six, since this panel is a quiet reminder alongside the
// actual sign-in task, not a second marketing pitch.
const BRAND_PANEL_HIGHLIGHTS = [
  { icon: ShoppingCart, label: 'Real-time sales & inventory' },
  { icon: Sparkles, label: 'AI assistant built in' },
  { icon: UserCog, label: 'Role-based access for your team' },
]

export default function Login() {
  const { login } = useAuth()
  const navigate = useNavigate()
  const location = useLocation()
  const redirectTo = location.state?.from?.pathname || '/dashboard'

  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [showPassword, setShowPassword] = useState(false)
  const [error, setError] = useState('')
  const [submitting, setSubmitting] = useState(false)

  // Picks up the message the global 401 interceptor (api/client.js) leaves
  // behind when it force-redirects here after a session goes bad
  // mid-use - read once on mount and cleared immediately so a plain page
  // refresh afterward doesn't keep re-showing it.
  useEffect(() => {
    const message = sessionStorage.getItem(SESSION_MESSAGE_KEY)
    if (message) {
      sessionStorage.removeItem(SESSION_MESSAGE_KEY)
      setError(message)
    }
  }, [])

  async function handleSubmit(event) {
    event.preventDefault()
    setError('')
    setSubmitting(true)

    try {
      await login(email, password)
      navigate(redirectTo, { replace: true })
    } catch (err) {
      setError(err.response?.data?.error || 'Something went wrong. Please try again.')
    } finally {
      setSubmitting(false)
    }
  }

  return (
    <div className="grid min-h-screen grid-cols-1 lg:grid-cols-2">
      {/* Brand panel - same navy + texture language as Landing.jsx's hero
          panel and CTA band, so this page reads as the same product.
          Hidden below lg; the form panel below carries a compact version
          of the mark instead. */}
      <div className="relative hidden overflow-hidden bg-brand-950 lg:flex lg:flex-col lg:justify-between lg:p-12 xl:p-16">
        <BrandTexture />

        <Link to="/" className="relative flex items-center gap-3 transition-opacity hover:opacity-80">
          <div className="flex h-11 w-11 items-center justify-center rounded-xl bg-accent-500/15 ring-1 ring-inset ring-accent-500/40">
            <BarChart3 size={22} className="text-accent-400" strokeWidth={2.25} />
          </div>
          <span className="text-2xl font-bold tracking-tight text-white">Pulse</span>
        </Link>

        <div className="relative">
          <p className="text-xs font-semibold tracking-[0.14em] text-accent-400 uppercase">
            AI-enhanced business intelligence
          </p>
          <h2 className="mt-3 text-3xl leading-tight font-black tracking-tight text-white text-balance xl:text-4xl">
            Sales, stock, and spending - all in one place.
          </h2>
          <ul className="mt-8 space-y-3.5">
            {BRAND_PANEL_HIGHLIGHTS.map(({ icon: Icon, label }) => (
              <li key={label} className="flex items-center gap-3">
                <span className="flex h-8 w-8 shrink-0 items-center justify-center rounded-lg bg-white/10 text-accent-400">
                  <Icon size={15} strokeWidth={2.25} />
                </span>
                <span className="text-sm font-medium text-brand-100">{label}</span>
              </li>
            ))}
          </ul>
        </div>

        <p className="relative text-xs text-brand-500">
          &copy; {new Date().getFullYear()} Pulse. Internal use only.
        </p>
      </div>

      {/* Form panel */}
      <div className="flex items-center justify-center bg-white px-6 py-16">
        <div className="w-full max-w-[400px]">
          {/* Compact mark shown only where the brand panel is hidden (below lg) */}
          <Link to="/" className="mb-8 flex items-center gap-2.5 transition-opacity hover:opacity-80 lg:hidden">
            <div className="flex h-10 w-10 items-center justify-center rounded-lg bg-accent-50 ring-1 ring-inset ring-accent-100">
              <BarChart3 size={20} className="text-accent-600" strokeWidth={2.25} />
            </div>
            <span className="text-xl font-bold tracking-tight text-slate-900">Pulse</span>
          </Link>

          <div className="mb-8">
            <p className="text-xs font-semibold tracking-[0.14em] text-accent-600 uppercase">Welcome back</p>
            <h1 className="mt-2 text-[1.75rem] leading-snug font-black tracking-tight text-slate-900 text-balance">
              Sign in to your dashboard
            </h1>
            <p className="mt-2 text-sm leading-relaxed text-slate-500">
              Enter your email and password to continue.
            </p>
          </div>

          <div className="rounded-2xl border border-slate-200 bg-white p-6 shadow-sm sm:p-8">
            {error && (
              <div
                role="alert"
                className="mb-5 flex items-start gap-2 rounded-lg border border-red-200 bg-red-50 px-3.5 py-3 text-sm text-red-700"
              >
                <AlertCircle size={16} className="mt-0.5 shrink-0" />
                <span>{error}</span>
              </div>
            )}

            <form className="space-y-5" onSubmit={handleSubmit} noValidate>
              <div>
                <label htmlFor="email" className="block text-sm font-medium text-slate-700">
                  Email
                </label>
                <div className="relative mt-1.5">
                  <Mail
                    size={18}
                    className="pointer-events-none absolute top-1/2 left-3 -translate-y-1/2 text-slate-400"
                  />
                  <input
                    id="email"
                    name="email"
                    type="email"
                    autoComplete="email"
                    required
                    value={email}
                    onChange={(event) => setEmail(event.target.value)}
                    className="block h-12 w-full rounded-lg border border-slate-300 pr-3.5 pl-10 text-sm text-slate-900 placeholder:text-slate-400 focus:border-accent-500 focus:ring-2 focus:ring-accent-500/30 focus:outline-none"
                    placeholder="you@company.com"
                  />
                </div>
              </div>

              <div>
                <label htmlFor="password" className="block text-sm font-medium text-slate-700">
                  Password
                </label>
                <div className="relative mt-1.5">
                  <Lock
                    size={18}
                    className="pointer-events-none absolute top-1/2 left-3 -translate-y-1/2 text-slate-400"
                  />
                  <input
                    id="password"
                    name="password"
                    type={showPassword ? 'text' : 'password'}
                    autoComplete="current-password"
                    required
                    value={password}
                    onChange={(event) => setPassword(event.target.value)}
                    className="block h-12 w-full rounded-lg border border-slate-300 pr-10 pl-10 text-sm text-slate-900 placeholder:text-slate-400 focus:border-accent-500 focus:ring-2 focus:ring-accent-500/30 focus:outline-none"
                    placeholder="••••••••"
                  />
                  <button
                    type="button"
                    onClick={() => setShowPassword((prev) => !prev)}
                    aria-label={showPassword ? 'Hide password' : 'Show password'}
                    className="absolute top-1/2 right-3 -translate-y-1/2 text-slate-400 transition-colors hover:text-slate-600"
                  >
                    {showPassword ? <EyeOff size={18} /> : <Eye size={18} />}
                  </button>
                </div>
              </div>

              <button
                type="submit"
                disabled={submitting}
                className="flex w-full items-center justify-center rounded-lg bg-accent-600 px-4 py-2.5 text-sm font-semibold text-white transition-colors hover:bg-accent-700 disabled:cursor-not-allowed disabled:opacity-60"
              >
                {submitting ? 'Signing in…' : 'Sign in'}
              </button>
            </form>
          </div>

          <p className="mt-8 text-center text-xs text-slate-400 lg:hidden">
            &copy; {new Date().getFullYear()} Pulse. Internal use only.
          </p>
        </div>
      </div>
    </div>
  )
}
