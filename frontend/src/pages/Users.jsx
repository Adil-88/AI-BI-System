import { useEffect, useRef, useState } from 'react'
import { Navigate } from 'react-router-dom'
import {
  AlertCircle,
  AlertTriangle,
  Check,
  ChevronLeft,
  ChevronRight,
  Copy,
  Eye,
  EyeOff,
  Inbox,
  KeyRound,
  Pencil,
  Plus,
  UserCheck,
  UserCog,
  UserX,
  X,
} from 'lucide-react'
import AppLayout from '../components/layout/AppLayout'
import { useAuth } from '../context/AuthContext'
import {
  createUser,
  deactivateUser,
  listUsers,
  reactivateUser,
  resetUserPassword,
  updateUser,
} from '../services/users'
import { formatDate } from '../utils/timestamp'
import { onDataChanged } from '../utils/dataChangeBus'
import { roleLabel } from '../utils/roles'

// financial_analyst's label is "Finance Manager" (see utils/roles.js) -
// the role key itself is unchanged, this is display text only.
const ASSIGNABLE_ROLES = [
  { value: 'sales_manager', label: 'Sales Manager' },
  { value: 'inventory_manager', label: 'Inventory Manager' },
  { value: 'financial_analyst', label: 'Finance Manager' },
]

const EMPTY_FORM = {
  name: '',
  email: '',
  password: '',
  role: ASSIGNABLE_ROLES[0].value,
}

function extractErrorMessage(err, fallback) {
  return err.response?.data?.error || fallback
}

// One distinct tone per role - same dot + soft-tint pill pattern as
// PaymentStatusPill/StatusPill elsewhere. business_owner gets the app's
// own accent (highest-authority role); the other three get a distinct
// stock Tailwind hue each so every role reads apart from the others at a
// glance, without introducing any new design tokens.
const ROLE_PILL_CLASSES = {
  business_owner: 'bg-accent-50 text-accent-700 ring-1 ring-inset ring-accent-600/20',
  sales_manager: 'bg-brand-50 text-brand-700 ring-1 ring-inset ring-brand-600/20',
  inventory_manager: 'bg-emerald-50 text-emerald-700 ring-1 ring-inset ring-emerald-600/20',
  financial_analyst: 'bg-violet-50 text-violet-700 ring-1 ring-inset ring-violet-600/20',
}

const ROLE_DOT_CLASSES = {
  business_owner: 'bg-accent-500',
  sales_manager: 'bg-brand-500',
  inventory_manager: 'bg-emerald-500',
  financial_analyst: 'bg-violet-500',
}

function RolePill({ role }) {
  return (
    <span
      className={`inline-flex items-center gap-1.5 rounded-full px-2.5 py-1 text-xs font-medium ${
        ROLE_PILL_CLASSES[role] || 'bg-slate-100 text-slate-600 ring-1 ring-inset ring-slate-300'
      }`}
    >
      <span className={`h-1.5 w-1.5 rounded-full ${ROLE_DOT_CLASSES[role] || 'bg-slate-400'}`} />
      {roleLabel(role)}
    </span>
  )
}

function InactivePill() {
  return (
    <span className="inline-flex items-center gap-1.5 rounded-full bg-slate-100 px-2.5 py-1 text-xs font-medium text-slate-500 ring-1 ring-inset ring-slate-300">
      <span className="h-1.5 w-1.5 rounded-full bg-slate-400" />
      Inactive
    </span>
  )
}

function userToFormValues(user) {
  return {
    name: user.name ?? '',
    email: user.email ?? '',
    role: user.role ?? ASSIGNABLE_ROLES[0].value,
  }
}

const PER_PAGE = 25

const inputClasses =
  'block w-full rounded-lg border border-slate-300 px-3.5 py-2.5 text-sm text-slate-900 placeholder:text-slate-400 focus:border-accent-500 focus:ring-2 focus:ring-accent-500/30 focus:outline-none'
const labelClasses = 'block text-sm font-medium text-slate-700'

function UserModal({ mode, initialValues, submitting, error, onSubmit, onClose }) {
  const [values, setValues] = useState(initialValues)
  const [showPassword, setShowPassword] = useState(false)

  function handleChange(field) {
    return (event) => setValues((prev) => ({ ...prev, [field]: event.target.value }))
  }

  function handleSubmit(event) {
    event.preventDefault()
    if (mode === 'create') {
      onSubmit({ name: values.name.trim(), email: values.email.trim(), password: values.password, role: values.role })
    } else {
      onSubmit({ name: values.name.trim(), email: values.email.trim(), role: values.role })
    }
  }

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/50 px-4">
      <div className="max-h-[90vh] w-full max-w-lg overflow-y-auto rounded-2xl border border-slate-200 bg-white p-6 shadow-2xl sm:p-8">
        <div className="mb-6 flex items-center justify-between gap-3">
          <div className="flex items-center gap-3">
            <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-lg bg-accent-50 text-accent-600">
              <UserCog size={18} />
            </div>
            <h2 className="text-lg font-semibold text-slate-900">
              {mode === 'edit' ? 'Edit user' : 'New user'}
            </h2>
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label="Close"
            className="rounded-lg p-1.5 text-slate-400 transition-colors hover:bg-slate-100 hover:text-slate-600"
          >
            <X size={20} />
          </button>
        </div>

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
            <label htmlFor="name" className={labelClasses}>
              Name
            </label>
            <input
              id="name"
              required
              maxLength={150}
              value={values.name}
              onChange={handleChange('name')}
              className={`mt-1.5 ${inputClasses}`}
              placeholder="Jane Doe"
            />
          </div>

          <div>
            <label htmlFor="email" className={labelClasses}>
              Email
            </label>
            <input
              id="email"
              type="email"
              required
              maxLength={120}
              value={values.email}
              onChange={handleChange('email')}
              className={`mt-1.5 ${inputClasses}`}
              placeholder="jane@example.com"
            />
          </div>

          {mode === 'create' && (
            <div>
              <label htmlFor="password" className={labelClasses}>
                Temporary password
              </label>
              <div className="relative mt-1.5">
                <input
                  id="password"
                  type={showPassword ? 'text' : 'password'}
                  required
                  minLength={8}
                  value={values.password}
                  onChange={handleChange('password')}
                  className={`${inputClasses} pr-10`}
                  placeholder="At least 8 characters"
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
              <p className="mt-1 text-xs text-slate-400">
                Share this with the employee - they can change it later from their own Settings page.
              </p>
            </div>
          )}

          <div>
            <label htmlFor="role" className={labelClasses}>
              Role
            </label>
            <select
              id="role"
              required
              value={values.role}
              onChange={handleChange('role')}
              className={`mt-1.5 ${inputClasses}`}
            >
              {ASSIGNABLE_ROLES.map((role) => (
                <option key={role.value} value={role.value}>
                  {role.label}
                </option>
              ))}
            </select>
          </div>

          <div className="flex items-center justify-end gap-3 pt-2">
            <button
              type="button"
              onClick={onClose}
              className="rounded-lg px-4 py-2.5 text-sm font-semibold text-slate-600 transition-colors hover:bg-slate-100"
            >
              Cancel
            </button>
            <button
              type="submit"
              disabled={submitting}
              className="rounded-lg bg-accent-600 px-4 py-2.5 text-sm font-semibold text-white transition-colors hover:bg-accent-700 disabled:cursor-not-allowed disabled:opacity-60"
            >
              {submitting ? 'Saving…' : 'Save'}
            </button>
          </div>
        </form>
      </div>
    </div>
  )
}

function ConfirmDeactivateDialog({ user, submitting, error, onConfirm, onCancel }) {
  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/50 px-4">
      <div className="w-full max-w-sm rounded-2xl border border-slate-200 bg-white p-6 shadow-2xl">
        <div className="flex items-center gap-3">
          <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-lg bg-amber-50 text-amber-600">
            <AlertTriangle size={18} />
          </div>
          <h2 className="text-lg font-semibold text-slate-900">Deactivate user</h2>
        </div>
        <p className="mt-4 text-sm text-slate-600">
          Are you sure you want to deactivate{' '}
          <span className="font-medium text-slate-900">{user.name}</span>? They won&rsquo;t be able to
          log in until reactivated. Their sales, expenses, and activity history stay exactly as they
          are.
        </p>

        {error && (
          <div
            role="alert"
            className="mt-4 flex items-start gap-2 rounded-lg border border-red-200 bg-red-50 px-3.5 py-3 text-sm text-red-700"
          >
            <AlertCircle size={16} className="mt-0.5 shrink-0" />
            <span>{error}</span>
          </div>
        )}

        <div className="mt-6 flex items-center justify-end gap-3">
          <button
            type="button"
            onClick={onCancel}
            className="rounded-lg px-4 py-2.5 text-sm font-semibold text-slate-600 transition-colors hover:bg-slate-100"
          >
            Cancel
          </button>
          <button
            type="button"
            onClick={onConfirm}
            disabled={submitting}
            className="rounded-lg bg-amber-600 px-4 py-2.5 text-sm font-semibold text-white transition-colors hover:bg-amber-700 disabled:cursor-not-allowed disabled:opacity-60"
          >
            {submitting ? 'Deactivating…' : 'Deactivate'}
          </button>
        </div>
      </div>
    </div>
  )
}

// No email-sending infrastructure exists for a real self-service "forgot
// password" flow, so this is the owner-only stand-in: generate a random
// temporary password and hand it to the owner to relay to the employee
// directly (in person, chat, whatever channel they'd already use).
function ConfirmResetPasswordDialog({ user, submitting, error, onConfirm, onCancel }) {
  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/50 px-4">
      <div className="w-full max-w-sm rounded-2xl border border-slate-200 bg-white p-6 shadow-2xl">
        <div className="flex items-center gap-3">
          <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-lg bg-accent-50 text-accent-600">
            <KeyRound size={18} />
          </div>
          <h2 className="text-lg font-semibold text-slate-900">Reset password</h2>
        </div>
        <p className="mt-4 text-sm text-slate-600">
          This generates a new temporary password for{' '}
          <span className="font-medium text-slate-900">{user.name}</span> and immediately signs them
          out everywhere. You&rsquo;ll need to share the new password with them yourself - it&rsquo;s
          shown only once, right after you confirm.
        </p>

        {error && (
          <div
            role="alert"
            className="mt-4 flex items-start gap-2 rounded-lg border border-red-200 bg-red-50 px-3.5 py-3 text-sm text-red-700"
          >
            <AlertCircle size={16} className="mt-0.5 shrink-0" />
            <span>{error}</span>
          </div>
        )}

        <div className="mt-6 flex items-center justify-end gap-3">
          <button
            type="button"
            onClick={onCancel}
            className="rounded-lg px-4 py-2.5 text-sm font-semibold text-slate-600 transition-colors hover:bg-slate-100"
          >
            Cancel
          </button>
          <button
            type="button"
            onClick={onConfirm}
            disabled={submitting}
            className="rounded-lg bg-accent-600 px-4 py-2.5 text-sm font-semibold text-white transition-colors hover:bg-accent-700 disabled:cursor-not-allowed disabled:opacity-60"
          >
            {submitting ? 'Resetting…' : 'Reset password'}
          </button>
        </div>
      </div>
    </div>
  )
}

function TemporaryPasswordModal({ user, password, onClose }) {
  const [copied, setCopied] = useState(false)

  async function handleCopy() {
    try {
      await navigator.clipboard.writeText(password)
      setCopied(true)
      setTimeout(() => setCopied(false), 2000)
    } catch {
      // Clipboard access can fail (permissions, non-HTTPS, etc.) - the
      // password stays visible on screen either way, so this is a
      // convenience, not the only way to get it.
    }
  }

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/50 px-4">
      <div className="w-full max-w-sm rounded-2xl border border-slate-200 bg-white p-6 shadow-2xl">
        <div className="flex items-center gap-3">
          <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-lg bg-emerald-50 text-emerald-600">
            <KeyRound size={18} />
          </div>
          <h2 className="text-lg font-semibold text-slate-900">Password reset</h2>
        </div>
        <p className="mt-4 text-sm text-slate-600">
          New temporary password for <span className="font-medium text-slate-900">{user.name}</span>.
          Share it with them now - it won&rsquo;t be shown again.
        </p>

        <div className="mt-4 flex items-center gap-2 rounded-lg border border-slate-300 bg-slate-50 px-3.5 py-3">
          <code className="flex-1 font-mono text-sm font-semibold tracking-wide text-slate-900 select-all">
            {password}
          </code>
          <button
            type="button"
            onClick={handleCopy}
            aria-label="Copy temporary password"
            className="flex items-center gap-1.5 rounded-lg px-2.5 py-1.5 text-xs font-medium text-slate-500 transition-colors hover:bg-slate-200 hover:text-slate-700"
          >
            {copied ? <Check size={14} className="text-emerald-600" /> : <Copy size={14} />}
            {copied ? 'Copied' : 'Copy'}
          </button>
        </div>

        <div className="mt-6 flex items-center justify-end">
          <button
            type="button"
            onClick={onClose}
            className="rounded-lg bg-accent-600 px-4 py-2.5 text-sm font-semibold text-white transition-colors hover:bg-accent-700"
          >
            Done
          </button>
        </div>
      </div>
    </div>
  )
}

export default function Users() {
  const { user: currentUser } = useAuth()

  const [users, setUsers] = useState([])
  const [total, setTotal] = useState(0)
  const [totalPages, setTotalPages] = useState(1)
  const [page, setPage] = useState(1)
  const [loading, setLoading] = useState(true)
  const [loadError, setLoadError] = useState('')

  const [modalMode, setModalMode] = useState(null) // null | 'create' | 'edit'
  const [editingUser, setEditingUser] = useState(null)
  const [formError, setFormError] = useState('')
  const [submitting, setSubmitting] = useState(false)

  const [deactivateTarget, setDeactivateTarget] = useState(null)
  const [deactivating, setDeactivating] = useState(false)
  const [deactivateError, setDeactivateError] = useState('')
  const [reactivatingId, setReactivatingId] = useState(null)
  const [rowActionError, setRowActionError] = useState('')

  const [resetPasswordTarget, setResetPasswordTarget] = useState(null)
  const [resettingPassword, setResettingPassword] = useState(false)
  const [resetPasswordError, setResetPasswordError] = useState('')
  const [temporaryPasswordResult, setTemporaryPasswordResult] = useState(null) // { user, password }

  // Guards against an out-of-order response overwriting a newer one on
  // rapid page changes.
  const loadAllRequestId = useRef(0)

  async function loadAll() {
    const requestId = ++loadAllRequestId.current
    setLoading(true)
    setLoadError('')
    try {
      const data = await listUsers({ page, per_page: PER_PAGE })
      if (requestId !== loadAllRequestId.current) return
      setUsers(data.items)
      setTotal(data.total)
      setTotalPages(data.total_pages)
    } catch (err) {
      if (requestId !== loadAllRequestId.current) return
      setLoadError(extractErrorMessage(err, 'Failed to load users. Please try again.'))
    } finally {
      if (requestId === loadAllRequestId.current) setLoading(false)
    }
  }

  useEffect(() => {
    // Skipping the fetch body (rather than skipping the effect/hook itself,
    // which would break the Rules of Hooks) for a non-owner avoids firing a
    // GET that's only ever going to 403 in the instant before the redirect
    // below takes effect.
    if (currentUser?.role !== 'business_owner') return
    loadAll()
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [page, currentUser?.role])

  // A user created/edited via the AI assistant (chatbot_tools.py's
  // create_user/edit_user, WRITE_TOOL_RESOURCE -> "user") used to leave this
  // page silently stale until a manual reload - same dataChangeBus pattern
  // every other list page already uses. Re-subscribed on the same deps as
  // the fetch effect above so it always refetches the page/role actually
  // being viewed.
  useEffect(() => {
    if (currentUser?.role !== 'business_owner') return undefined
    return onDataChanged('user', loadAll)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [page, currentUser?.role])

  // Basic page-local guard: this page is meaningless (and its data 403s
  // anyway) for anyone but the business owner. Full route-level RBAC is
  // separate, broader work - this just stops a non-owner who navigates
  // here directly from seeing an empty/broken page. Placed after every
  // hook above so hook order stays unconditional across renders.
  if (currentUser?.role !== 'business_owner') {
    return <Navigate to="/dashboard" replace />
  }

  function openCreateModal() {
    setEditingUser(null)
    setFormError('')
    setModalMode('create')
  }

  function openEditModal(user) {
    setEditingUser(user)
    setFormError('')
    setModalMode('edit')
  }

  function closeModal() {
    setModalMode(null)
    setEditingUser(null)
    setFormError('')
  }

  async function handleSubmit(payload) {
    setSubmitting(true)
    setFormError('')
    try {
      if (modalMode === 'edit') {
        const updated = await updateUser(editingUser.id, payload)
        setUsers((prev) => prev.map((u) => (u.id === updated.id ? updated : u)))
      } else {
        await createUser(payload)
        // A new user may or may not land on the currently viewed page -
        // refetch rather than guess by splicing local state.
        await loadAll()
      }
      closeModal()
    } catch (err) {
      setFormError(extractErrorMessage(err, 'Failed to save user. Please check the form and try again.'))
    } finally {
      setSubmitting(false)
    }
  }

  function openDeactivateConfirm(user) {
    setRowActionError('')
    setDeactivateError('')
    setDeactivateTarget(user)
  }

  function closeDeactivateConfirm() {
    setDeactivateTarget(null)
    setDeactivateError('')
  }

  async function handleDeactivateConfirm() {
    setDeactivating(true)
    setDeactivateError('')
    try {
      const updated = await deactivateUser(deactivateTarget.id)
      setUsers((prev) => prev.map((u) => (u.id === updated.id ? updated : u)))
      closeDeactivateConfirm()
    } catch (err) {
      setDeactivateError(extractErrorMessage(err, 'Failed to deactivate user.'))
    } finally {
      setDeactivating(false)
    }
  }

  async function handleReactivate(user) {
    setRowActionError('')
    setReactivatingId(user.id)
    try {
      const updated = await reactivateUser(user.id)
      setUsers((prev) => prev.map((u) => (u.id === updated.id ? updated : u)))
    } catch (err) {
      setRowActionError(extractErrorMessage(err, 'Failed to reactivate user.'))
    } finally {
      setReactivatingId(null)
    }
  }

  function openResetPasswordConfirm(user) {
    setRowActionError('')
    setResetPasswordError('')
    setResetPasswordTarget(user)
  }

  function closeResetPasswordConfirm() {
    setResetPasswordTarget(null)
    setResetPasswordError('')
  }

  async function handleResetPasswordConfirm() {
    setResettingPassword(true)
    setResetPasswordError('')
    try {
      const { temporary_password, ...updated } = await resetUserPassword(resetPasswordTarget.id)
      setUsers((prev) => prev.map((u) => (u.id === updated.id ? updated : u)))
      setTemporaryPasswordResult({ user: updated, password: temporary_password })
      closeResetPasswordConfirm()
    } catch (err) {
      setResetPasswordError(extractErrorMessage(err, 'Failed to reset password.'))
    } finally {
      setResettingPassword(false)
    }
  }

  return (
    <AppLayout title="Users" subtitle="Employee accounts">
      <div className="space-y-6">
        <div className="flex items-center justify-between">
          <p className="text-sm text-slate-500">
            {loading ? 'Loading…' : `${total} user${total === 1 ? '' : 's'}`}
          </p>
          <button
            type="button"
            onClick={openCreateModal}
            disabled={loading}
            className="flex items-center gap-2 rounded-lg bg-accent-600 px-4 py-2.5 text-sm font-semibold text-white transition-colors hover:bg-accent-700 disabled:cursor-not-allowed disabled:opacity-60"
          >
            <Plus size={18} />
            New User
          </button>
        </div>

        {loadError && (
          <div
            role="alert"
            className="flex items-start gap-2 rounded-xl border border-red-200 bg-red-50 px-3.5 py-3 text-sm text-red-700"
          >
            <AlertCircle size={16} className="mt-0.5 shrink-0" />
            <span>{loadError}</span>
          </div>
        )}

        {rowActionError && (
          <div
            role="alert"
            className="flex items-start gap-2 rounded-xl border border-red-200 bg-red-50 px-3.5 py-3 text-sm text-red-700"
          >
            <AlertCircle size={16} className="mt-0.5 shrink-0" />
            <span>{rowActionError}</span>
          </div>
        )}

        <div className="overflow-hidden rounded-2xl border border-slate-200 bg-white shadow-sm">
          <div className="overflow-x-auto">
            <table className="w-full text-left text-sm">
              <thead className="border-b border-slate-200 bg-slate-50 text-xs font-medium tracking-wide text-slate-500 uppercase">
                <tr>
                  <th className="px-4 py-3">Name</th>
                  <th className="px-4 py-3">Email</th>
                  <th className="px-4 py-3">Role</th>
                  <th className="px-4 py-3">Created</th>
                  <th className="px-4 py-3 text-right">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {loading &&
                  Array.from({ length: 8 }).map((_, index) => (
                    <tr key={index} className="animate-pulse">
                      <td className="px-4 py-3.5">
                        <div className="h-3.5 w-28 rounded-full bg-slate-200" />
                      </td>
                      <td className="px-4 py-3.5">
                        <div className="h-3.5 w-36 rounded-full bg-slate-200" />
                      </td>
                      <td className="px-4 py-3.5">
                        <div className="h-5 w-28 rounded-full bg-slate-200" />
                      </td>
                      <td className="px-4 py-3.5">
                        <div className="h-3.5 w-20 rounded-full bg-slate-200" />
                      </td>
                      <td className="px-4 py-3.5">
                        <div className="ml-auto h-3.5 w-8 rounded-full bg-slate-200" />
                      </td>
                    </tr>
                  ))}

                {!loading && users.length === 0 && !loadError && (
                  <tr>
                    <td colSpan={5} className="px-4 py-12 text-center text-slate-400">
                      <div className="flex flex-col items-center gap-2">
                        <Inbox size={22} className="text-slate-300" />
                        No users found.
                      </div>
                    </td>
                  </tr>
                )}

                {!loading &&
                  users.map((user) => {
                    const isOwner = user.role === 'business_owner'
                    const isInactive = user.is_active === false
                    return (
                      <tr
                        key={user.id}
                        className={`transition-colors hover:bg-slate-50 ${isInactive ? 'opacity-60' : ''}`}
                      >
                        <td className="px-4 py-3.5 font-medium text-slate-900">{user.name}</td>
                        <td className="px-4 py-3.5 text-slate-600">{user.email}</td>
                        <td className="px-4 py-3.5">
                          <div className="flex flex-wrap items-center gap-1.5">
                            <RolePill role={user.role} />
                            {isInactive && <InactivePill />}
                          </div>
                        </td>
                        <td className="px-4 py-3.5 text-slate-600">{formatDate(user.created_at)}</td>
                        <td className="px-4 py-3.5">
                          <div className="flex items-center justify-end gap-1">
                            {!isOwner && (
                              <>
                                <button
                                  type="button"
                                  onClick={() => openEditModal(user)}
                                  aria-label={`Edit ${user.name}`}
                                  className="rounded-lg p-2 text-slate-500 transition-colors hover:bg-slate-100 hover:text-slate-700"
                                >
                                  <Pencil size={16} />
                                </button>
                                <button
                                  type="button"
                                  onClick={() => openResetPasswordConfirm(user)}
                                  aria-label={`Reset password for ${user.name}`}
                                  className="rounded-lg p-2 text-slate-500 transition-colors hover:bg-brand-50 hover:text-brand-600"
                                >
                                  <KeyRound size={16} />
                                </button>
                                {isInactive ? (
                                  <button
                                    type="button"
                                    onClick={() => handleReactivate(user)}
                                    disabled={reactivatingId === user.id}
                                    aria-label={`Reactivate ${user.name}`}
                                    className="rounded-lg p-2 text-slate-500 transition-colors hover:bg-emerald-50 hover:text-emerald-600 disabled:cursor-not-allowed disabled:opacity-60"
                                  >
                                    <UserCheck size={16} />
                                  </button>
                                ) : (
                                  <button
                                    type="button"
                                    onClick={() => openDeactivateConfirm(user)}
                                    aria-label={`Deactivate ${user.name}`}
                                    className="rounded-lg p-2 text-slate-500 transition-colors hover:bg-amber-50 hover:text-amber-600"
                                  >
                                    <UserX size={16} />
                                  </button>
                                )}
                              </>
                            )}
                          </div>
                        </td>
                      </tr>
                    )
                  })}
              </tbody>
            </table>
          </div>
        </div>

        {totalPages > 1 && (
          <div className="flex items-center justify-center gap-4">
            <button
              type="button"
              onClick={() => setPage((prev) => Math.max(1, prev - 1))}
              disabled={loading || page <= 1}
              className="flex items-center gap-1.5 rounded-lg border border-slate-300 bg-white px-3 py-2 text-xs font-medium text-slate-600 transition-colors hover:bg-slate-100 disabled:cursor-not-allowed disabled:opacity-50"
            >
              <ChevronLeft size={14} />
              Previous
            </button>
            <p className="text-sm text-slate-500 tabular-nums">
              Page {page} of {totalPages}
            </p>
            <button
              type="button"
              onClick={() => setPage((prev) => Math.min(totalPages, prev + 1))}
              disabled={loading || page >= totalPages}
              className="flex items-center gap-1.5 rounded-lg border border-slate-300 bg-white px-3 py-2 text-xs font-medium text-slate-600 transition-colors hover:bg-slate-100 disabled:cursor-not-allowed disabled:opacity-50"
            >
              Next
              <ChevronRight size={14} />
            </button>
          </div>
        )}
      </div>

      {modalMode && (
        <UserModal
          mode={modalMode}
          initialValues={modalMode === 'edit' ? userToFormValues(editingUser) : EMPTY_FORM}
          submitting={submitting}
          error={formError}
          onSubmit={handleSubmit}
          onClose={closeModal}
        />
      )}

      {deactivateTarget && (
        <ConfirmDeactivateDialog
          user={deactivateTarget}
          submitting={deactivating}
          error={deactivateError}
          onConfirm={handleDeactivateConfirm}
          onCancel={closeDeactivateConfirm}
        />
      )}

      {resetPasswordTarget && (
        <ConfirmResetPasswordDialog
          user={resetPasswordTarget}
          submitting={resettingPassword}
          error={resetPasswordError}
          onConfirm={handleResetPasswordConfirm}
          onCancel={closeResetPasswordConfirm}
        />
      )}

      {temporaryPasswordResult && (
        <TemporaryPasswordModal
          user={temporaryPasswordResult.user}
          password={temporaryPasswordResult.password}
          onClose={() => setTemporaryPasswordResult(null)}
        />
      )}
    </AppLayout>
  )
}
