import { useEffect, useState } from 'react'
import {
  AlertCircle,
  Building2,
  CheckCircle2,
  Coins,
  RefreshCw,
  SlidersHorizontal,
  User,
} from 'lucide-react'
import AppLayout from '../components/layout/AppLayout'
import { useAuth } from '../context/AuthContext'
import { useBusinessSettings } from '../context/BusinessSettingsContext'
import { updateProfile } from '../api/client'
import { updateBusinessSettings } from '../services/settings'

function extractErrorMessage(err, fallback) {
  return err.response?.data?.error || fallback
}

const inputClasses =
  'block w-full rounded-lg border border-slate-300 px-3.5 py-2.5 text-sm text-slate-900 placeholder:text-slate-400 focus:border-accent-500 focus:ring-2 focus:ring-accent-500/30 focus:outline-none'
const labelClasses = 'block text-sm font-medium text-slate-700'
const buttonClasses =
  'rounded-lg bg-accent-600 px-4 py-2.5 text-sm font-semibold text-white transition-colors hover:bg-accent-700 disabled:cursor-not-allowed disabled:opacity-60'

// The value stored in business_settings.currency_symbol is the literal
// symbol/code string itself (e.g. "RM", "$") - there's no separate
// code/symbol mapping in the schema, so the option value IS what gets saved.
const CURRENCY_OPTIONS = [
  { value: 'RM', label: 'RM - Malaysian Ringgit' },
  { value: '$', label: '$ - US Dollar' },
  { value: '€', label: '€ - Euro' },
  { value: '£', label: '£ - British Pound' },
  { value: 'SAR', label: 'SAR - Saudi Riyal' },
  { value: '¥', label: '¥ - Japanese Yen' },
]

function SectionCard({ icon: Icon, title, description, children }) {
  return (
    <section className="rounded-2xl border border-slate-200 bg-white p-6 shadow-sm">
      <div className="flex items-center gap-3">
        <div className="flex h-9 w-9 shrink-0 items-center justify-center rounded-lg bg-slate-100 text-slate-600">
          <Icon size={18} />
        </div>
        <div>
          <h2 className="text-sm font-semibold text-slate-900">{title}</h2>
          {description && <p className="text-xs text-slate-500">{description}</p>}
        </div>
      </div>
      <div className="mt-6">{children}</div>
    </section>
  )
}

function Banner({ tone, children }) {
  const isSuccess = tone === 'success'
  const Icon = isSuccess ? CheckCircle2 : AlertCircle
  return (
    <div
      role="alert"
      className={`mb-5 flex items-start gap-3 rounded-xl border px-4 py-3.5 text-sm ${
        isSuccess ? 'border-emerald-200 bg-emerald-50 text-emerald-700' : 'border-red-200 bg-red-50 text-red-700'
      }`}
    >
      <div
        className={`flex h-6 w-6 shrink-0 items-center justify-center rounded-full ${
          isSuccess ? 'bg-emerald-100' : 'bg-red-100'
        }`}
      >
        <Icon size={14} />
      </div>
      <span className="pt-0.5 font-medium">{children}</span>
    </div>
  )
}

export default function Settings() {
  const { user, updateUser } = useAuth()
  const { settings, setSettings, loading: settingsLoading, error: settingsLoadError, loaded: settingsLoaded, refetch: refetchSettings } =
    useBusinessSettings()
  // Business info and preferences map to PUT /api/settings/business, which
  // is business_owner-only on the backend - hide those sections for every
  // other role rather than showing a form that will just 403 on submit.
  const isBusinessOwner = user?.role === 'business_owner'
  // Both Business Info and Preferences forms are seeded from `settings` and
  // always submit their FULL field set (not a diff of only what changed) -
  // if the initial load silently failed, `settings` would otherwise still
  // be sitting on DEFAULT_SETTINGS (blank name/address/contact, currency
  // reset to "RM"), and clicking Save would overwrite the real singleton
  // settings row with those defaults with no warning at all. Both Save
  // buttons below are disabled until `settingsLoaded` is true, so a failed
  // load can never silently turn into a destructive save - it can only
  // ever block the form and prompt a retry (see the banner below).

  const [profileValues, setProfileValues] = useState({ name: '', email: '', password: '' })
  const [profileSubmitting, setProfileSubmitting] = useState(false)
  const [profileError, setProfileError] = useState('')
  const [profileSuccess, setProfileSuccess] = useState('')

  useEffect(() => {
    if (user) {
      setProfileValues({ name: user.name ?? '', email: user.email ?? '', password: '' })
    }
  }, [user])

  async function handleProfileSubmit(event) {
    event.preventDefault()
    setProfileSubmitting(true)
    setProfileError('')
    setProfileSuccess('')
    try {
      const payload = { name: profileValues.name.trim(), email: profileValues.email.trim() }
      if (profileValues.password) payload.password = profileValues.password
      const { data } = await updateProfile(payload)
      updateUser(data)
      setProfileValues((prev) => ({ ...prev, password: '' }))
      setProfileSuccess('Profile updated.')
    } catch (err) {
      setProfileError(extractErrorMessage(err, 'Failed to update profile. Please try again.'))
    } finally {
      setProfileSubmitting(false)
    }
  }

  const [businessValues, setBusinessValues] = useState({
    business_name: '',
    address: '',
    contact_email: '',
    contact_phone: '',
  })
  const [businessSubmitting, setBusinessSubmitting] = useState(false)
  const [businessError, setBusinessError] = useState('')
  const [businessSuccess, setBusinessSuccess] = useState('')

  useEffect(() => {
    setBusinessValues({
      business_name: settings.business_name ?? '',
      address: settings.address ?? '',
      contact_email: settings.contact_email ?? '',
      contact_phone: settings.contact_phone ?? '',
    })
  }, [settings])

  async function handleBusinessSubmit(event) {
    event.preventDefault()
    // Belt-and-braces: the button itself is already disabled in this case,
    // but the guard lives here too rather than trusting only the UI state.
    if (!settingsLoaded) return
    setBusinessSubmitting(true)
    setBusinessError('')
    setBusinessSuccess('')
    try {
      const payload = {
        business_name: businessValues.business_name.trim() || null,
        address: businessValues.address.trim() || null,
        contact_email: businessValues.contact_email.trim() || null,
        contact_phone: businessValues.contact_phone.trim() || null,
      }
      const data = await updateBusinessSettings(payload)
      setSettings(data)
      setBusinessSuccess('Business info updated.')
    } catch (err) {
      setBusinessError(extractErrorMessage(err, 'Failed to update business info. Please try again.'))
    } finally {
      setBusinessSubmitting(false)
    }
  }

  const [preferencesValues, setPreferencesValues] = useState({
    currency_symbol: 'RM',
  })
  const [preferencesSubmitting, setPreferencesSubmitting] = useState(false)
  const [preferencesError, setPreferencesError] = useState('')
  const [preferencesSuccess, setPreferencesSuccess] = useState('')

  useEffect(() => {
    const isKnownCurrency = CURRENCY_OPTIONS.some((option) => option.value === settings.currency_symbol)
    setPreferencesValues({
      currency_symbol: isKnownCurrency ? settings.currency_symbol : 'RM',
    })
  }, [settings])

  async function handlePreferencesSubmit(event) {
    event.preventDefault()
    if (!settingsLoaded) return
    setPreferencesSubmitting(true)
    setPreferencesError('')
    setPreferencesSuccess('')
    try {
      // low_stock_alert_enabled is deliberately not sent - the toggle for it
      // has been removed (low-stock alerts are now always on, see
      // Header.jsx) and this endpoint no longer needs to touch that column.
      const payload = {
        currency_symbol: preferencesValues.currency_symbol.trim() || 'RM',
      }
      const data = await updateBusinessSettings(payload)
      setSettings(data)
      setPreferencesSuccess('Preferences updated.')
    } catch (err) {
      setPreferencesError(extractErrorMessage(err, 'Failed to update preferences. Please try again.'))
    } finally {
      setPreferencesSubmitting(false)
    }
  }

  return (
    <AppLayout title="Settings" subtitle="Account & preferences">
      <div className="space-y-6">
        <SectionCard icon={User} title="Profile" description="Your account name, email, and password">
          {profileError && <Banner tone="error">{profileError}</Banner>}
          {profileSuccess && <Banner tone="success">{profileSuccess}</Banner>}
          <form className="space-y-5" onSubmit={handleProfileSubmit} noValidate>
            <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
              <div>
                <label htmlFor="profile_name" className={labelClasses}>
                  Name
                </label>
                <input
                  id="profile_name"
                  required
                  value={profileValues.name}
                  onChange={(event) =>
                    setProfileValues((prev) => ({ ...prev, name: event.target.value }))
                  }
                  className={`mt-1.5 ${inputClasses}`}
                />
              </div>
              <div>
                <label htmlFor="profile_email" className={labelClasses}>
                  Email
                </label>
                <input
                  id="profile_email"
                  type="email"
                  required
                  value={profileValues.email}
                  onChange={(event) =>
                    setProfileValues((prev) => ({ ...prev, email: event.target.value }))
                  }
                  className={`mt-1.5 ${inputClasses}`}
                />
              </div>
            </div>

            <div>
              <label htmlFor="profile_password" className={labelClasses}>
                New password
              </label>
              <input
                id="profile_password"
                type="password"
                value={profileValues.password}
                onChange={(event) =>
                  setProfileValues((prev) => ({ ...prev, password: event.target.value }))
                }
                className={`mt-1.5 ${inputClasses}`}
                placeholder="Leave blank to keep current password"
              />
            </div>

            <div className="flex justify-end">
              <button type="submit" disabled={profileSubmitting} className={buttonClasses}>
                {profileSubmitting ? 'Saving…' : 'Save profile'}
              </button>
            </div>
          </form>
        </SectionCard>

        {isBusinessOwner && settingsLoadError && !settingsLoading && (
          <div className="flex items-start gap-3 rounded-2xl border border-red-200 bg-red-50 p-5">
            <div className="flex h-9 w-9 shrink-0 items-center justify-center rounded-lg bg-red-100 text-red-600">
              <AlertCircle size={18} />
            </div>
            <div className="flex-1">
              <p className="text-sm font-semibold text-red-800">Couldn&rsquo;t load business settings</p>
              <p className="mt-1 text-xs text-red-700">
                {settingsLoadError} Business info and preferences are locked until this loads
                successfully - saving over an unloaded form could overwrite your real settings with
                blank defaults.
              </p>
            </div>
            <button
              type="button"
              onClick={refetchSettings}
              className="flex shrink-0 items-center gap-1.5 rounded-lg border border-red-300 bg-white px-3 py-2 text-xs font-semibold text-red-700 transition-colors hover:bg-red-100"
            >
              <RefreshCw size={13} />
              Retry
            </button>
          </div>
        )}

        {isBusinessOwner && (
          <SectionCard
            icon={Building2}
            title="Business info"
            description="Shown on invoices and used across reports"
          >
            {businessError && <Banner tone="error">{businessError}</Banner>}
            {businessSuccess && <Banner tone="success">{businessSuccess}</Banner>}
            <form className="space-y-5" onSubmit={handleBusinessSubmit} noValidate>
              <div>
                <label htmlFor="business_name" className={labelClasses}>
                  Business name
                </label>
                <input
                  id="business_name"
                  maxLength={150}
                  value={businessValues.business_name}
                  onChange={(event) =>
                    setBusinessValues((prev) => ({ ...prev, business_name: event.target.value }))
                  }
                  className={`mt-1.5 ${inputClasses}`}
                  placeholder="Acme Office Supplies"
                />
              </div>

              <div>
                <label htmlFor="business_address" className={labelClasses}>
                  Address
                </label>
                <input
                  id="business_address"
                  value={businessValues.address}
                  onChange={(event) =>
                    setBusinessValues((prev) => ({ ...prev, address: event.target.value }))
                  }
                  className={`mt-1.5 ${inputClasses}`}
                />
              </div>

              <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
                <div>
                  <label htmlFor="business_email" className={labelClasses}>
                    Contact email
                  </label>
                  <input
                    id="business_email"
                    type="email"
                    maxLength={120}
                    value={businessValues.contact_email}
                    onChange={(event) =>
                      setBusinessValues((prev) => ({ ...prev, contact_email: event.target.value }))
                    }
                    className={`mt-1.5 ${inputClasses}`}
                  />
                </div>
                <div>
                  <label htmlFor="business_phone" className={labelClasses}>
                    Contact phone
                  </label>
                  <input
                    id="business_phone"
                    maxLength={50}
                    value={businessValues.contact_phone}
                    onChange={(event) =>
                      setBusinessValues((prev) => ({ ...prev, contact_phone: event.target.value }))
                    }
                    className={`mt-1.5 ${inputClasses}`}
                  />
                </div>
              </div>

              <div className="flex justify-end">
                <button
                  type="submit"
                  disabled={businessSubmitting || !settingsLoaded}
                  className={buttonClasses}
                >
                  {businessSubmitting ? 'Saving…' : 'Save business info'}
                </button>
              </div>
            </form>
          </SectionCard>
        )}

        {isBusinessOwner && (
          <SectionCard icon={SlidersHorizontal} title="Preferences" description="Currency display">
            {preferencesError && <Banner tone="error">{preferencesError}</Banner>}
            {preferencesSuccess && <Banner tone="success">{preferencesSuccess}</Banner>}
            <form className="space-y-5" onSubmit={handlePreferencesSubmit} noValidate>
              <div className="max-w-xs">
                <label htmlFor="currency_symbol" className={labelClasses}>
                  Currency
                </label>
                <div className="relative mt-1.5">
                  <Coins
                    size={16}
                    className="pointer-events-none absolute top-1/2 left-3 -translate-y-1/2 text-slate-400"
                  />
                  <select
                    id="currency_symbol"
                    value={preferencesValues.currency_symbol}
                    onChange={(event) =>
                      setPreferencesValues((prev) => ({ ...prev, currency_symbol: event.target.value }))
                    }
                    className={`${inputClasses} pl-9`}
                  >
                    {CURRENCY_OPTIONS.map((option) => (
                      <option key={option.value} value={option.value}>
                        {option.label}
                      </option>
                    ))}
                  </select>
                </div>
                <p className="mt-1.5 text-xs text-slate-500">
                  Used everywhere money is displayed, e.g. &ldquo;{preferencesValues.currency_symbol || 'RM'}{' '}
                  121.19&rdquo;.
                </p>
              </div>

              <div className="flex justify-end">
                <button
                  type="submit"
                  disabled={preferencesSubmitting || !settingsLoaded}
                  className={buttonClasses}
                >
                  {preferencesSubmitting ? 'Saving…' : 'Save preferences'}
                </button>
              </div>
            </form>
          </SectionCard>
        )}
      </div>
    </AppLayout>
  )
}
