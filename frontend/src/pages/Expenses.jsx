import { useEffect, useRef, useState } from 'react'
import {
  AlertCircle,
  AlertTriangle,
  ChevronLeft,
  ChevronRight,
  Inbox,
  Pencil,
  Plus,
  Receipt,
  Search,
  SlidersHorizontal,
  Trash2,
  X,
} from 'lucide-react'
import AppLayout from '../components/layout/AppLayout'
import { useAuth } from '../context/AuthContext'
import { useFormatCurrency } from '../context/BusinessSettingsContext'
import {
  createExpense,
  deleteExpense,
  listExpenses,
  updateExpense,
} from '../services/expenses'
import { onDataChanged } from '../utils/dataChangeBus'

const EMPTY_FORM = {
  description: '',
  category: '',
  amount: '',
  expense_date: '',
}

// Deliberately NOT using the shared UTC-aware formatDate from
// utils/timestamp.js here. expense_date is stored as a DateTime column but
// is never a genuine "when did this happen" instant - the backend's
// _parse_expense_date (routes/expenses.py) builds it straight from the
// user-submitted YYYY-MM-DD via datetime.strptime, never datetime.utcnow(),
// so "2026-08-15" always serializes as "2026-08-15T00:00:00" with no real
// UTC-instant meaning behind the T00:00:00. Reinterpreting that as UTC and
// reprojecting to the viewer's local time (the fix applied elsewhere) would
// actually shift the displayed date for negative-UTC-offset viewers, since
// there's nothing to convert - a due/expense date means the same calendar
// day to every viewer everywhere, unlike sale_date/order_date/created_at,
// which really are UTC instants of when something occurred.
function formatDate(value) {
  if (!value) return '-'
  return value.slice(0, 10)
}

function extractErrorMessage(err, fallback) {
  return err.response?.data?.error || fallback
}

function expenseToFormValues(expense) {
  return {
    description: expense.description ?? '',
    category: expense.category ?? '',
    amount: expense.amount != null ? String(expense.amount) : '',
    expense_date: expense.expense_date ? expense.expense_date.slice(0, 10) : '',
  }
}

function buildPayload(values) {
  return {
    description: values.description.trim(),
    category: values.category.trim(),
    amount: values.amount === '' ? null : Number(values.amount),
    expense_date: values.expense_date || null,
  }
}

const inputClasses =
  'block w-full rounded-lg border border-slate-300 px-3.5 py-2.5 text-sm text-slate-900 placeholder:text-slate-400 focus:border-accent-500 focus:ring-2 focus:ring-accent-500/30 focus:outline-none'
const labelClasses = 'block text-sm font-medium text-slate-700'

const PER_PAGE = 25
// Search/category fire a server request per change - debounced so they
// don't send one per keystroke while the user is still typing.
const FILTER_DEBOUNCE_MS = 350

function ExpenseModal({ title, initialValues, submitting, error, onSubmit, onClose }) {
  const [values, setValues] = useState(initialValues)

  function handleChange(field) {
    return (event) => setValues((prev) => ({ ...prev, [field]: event.target.value }))
  }

  function handleSubmit(event) {
    event.preventDefault()
    onSubmit(values)
  }

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/50 px-4">
      <div className="max-h-[90vh] w-full max-w-lg overflow-y-auto rounded-2xl border border-slate-200 bg-white p-6 shadow-2xl sm:p-8">
        <div className="mb-6 flex items-center justify-between gap-3">
          <div className="flex items-center gap-3">
            <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-lg bg-accent-50 text-accent-600">
              <Receipt size={18} />
            </div>
            <h2 className="text-lg font-semibold text-slate-900">{title}</h2>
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
            <label htmlFor="description" className={labelClasses}>
              Description
            </label>
            <input
              id="description"
              required
              maxLength={255}
              value={values.description}
              onChange={handleChange('description')}
              className={`mt-1.5 ${inputClasses}`}
              placeholder="Office rent"
            />
          </div>

          <div className="grid grid-cols-2 gap-4">
            <div>
              <label htmlFor="category" className={labelClasses}>
                Category
              </label>
              <input
                id="category"
                required
                maxLength={100}
                value={values.category}
                onChange={handleChange('category')}
                className={`mt-1.5 ${inputClasses}`}
                placeholder="Rent"
              />
            </div>

            <div>
              <label htmlFor="amount" className={labelClasses}>
                Amount
              </label>
              <input
                id="amount"
                type="number"
                step="0.01"
                min="0"
                required
                value={values.amount}
                onChange={handleChange('amount')}
                className={`mt-1.5 ${inputClasses}`}
                placeholder="0.00"
              />
            </div>
          </div>

          <div>
            <label htmlFor="expense_date" className={labelClasses}>
              Date
            </label>
            <input
              id="expense_date"
              type="date"
              required
              value={values.expense_date}
              onChange={handleChange('expense_date')}
              className={`mt-1.5 ${inputClasses}`}
            />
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

function ConfirmDeleteDialog({ expense, submitting, onConfirm, onCancel }) {
  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/50 px-4">
      <div className="w-full max-w-sm rounded-2xl border border-slate-200 bg-white p-6 shadow-2xl">
        <div className="flex items-center gap-3">
          <div className="flex h-10 w-10 shrink-0 items-center justify-center rounded-lg bg-red-50 text-red-600">
            <AlertTriangle size={18} />
          </div>
          <h2 className="text-lg font-semibold text-slate-900">Delete expense</h2>
        </div>
        <p className="mt-4 text-sm text-slate-600">
          Are you sure you want to delete{' '}
          <span className="font-medium text-slate-900">{expense.description}</span>? This
          can&rsquo;t be undone.
        </p>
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
            className="rounded-lg bg-red-600 px-4 py-2.5 text-sm font-semibold text-white transition-colors hover:bg-red-700 disabled:cursor-not-allowed disabled:opacity-60"
          >
            {submitting ? 'Deleting…' : 'Delete'}
          </button>
        </div>
      </div>
    </div>
  )
}

export default function Expenses() {
  const { user } = useAuth()
  // Mirrors the backend's MUTATE_ROLES for expenses - sales_manager and
  // inventory_manager are view-only here.
  const canMutate = user?.role === 'business_owner' || user?.role === 'financial_analyst'
  const formatCurrency = useFormatCurrency()
  const [expenses, setExpenses] = useState([])
  const [total, setTotal] = useState(0)
  const [totalPages, setTotalPages] = useState(1)
  const [page, setPage] = useState(1)
  const [loading, setLoading] = useState(true)
  const [loadError, setLoadError] = useState('')

  const [modalMode, setModalMode] = useState(null) // null | 'create' | 'edit'
  const [editingExpense, setEditingExpense] = useState(null)
  const [formError, setFormError] = useState('')
  const [submitting, setSubmitting] = useState(false)

  const [deleteTarget, setDeleteTarget] = useState(null)
  const [deleting, setDeleting] = useState(false)

  const [categoryInput, setCategoryInput] = useState('')
  const [categoryFilter, setCategoryFilter] = useState('')
  const [searchInput, setSearchInput] = useState('')
  const [searchQuery, setSearchQuery] = useState('')
  const [dateFrom, setDateFrom] = useState('')
  const [dateTo, setDateTo] = useState('')

  useEffect(() => {
    const id = setTimeout(() => setCategoryFilter(categoryInput.trim()), FILTER_DEBOUNCE_MS)
    return () => clearTimeout(id)
  }, [categoryInput])

  useEffect(() => {
    const id = setTimeout(() => setSearchQuery(searchInput.trim()), FILTER_DEBOUNCE_MS)
    return () => clearTimeout(id)
  }, [searchInput])

  useEffect(() => {
    setPage(1)
  }, [categoryFilter, searchQuery, dateFrom, dateTo])

  // Guards against an out-of-order response overwriting a newer one - the
  // two date filters (unlike search/category) fire immediately on every
  // change with no debounce, so rapid date edits could otherwise land in
  // any order and leave the wrong result on screen.
  const loadAllRequestId = useRef(0)

  async function loadAll() {
    const requestId = ++loadAllRequestId.current
    setLoading(true)
    setLoadError('')
    try {
      const params = { page, per_page: PER_PAGE }
      if (categoryFilter) params.category = categoryFilter
      if (searchQuery) params.search = searchQuery
      if (dateFrom) params.date_from = dateFrom
      if (dateTo) params.date_to = dateTo
      const data = await listExpenses(params)
      if (requestId !== loadAllRequestId.current) return
      if (data.items.length === 0 && data.page > 1 && data.total > 0) {
        setPage(data.page - 1)
        return
      }
      setExpenses(data.items)
      setTotal(data.total)
      setTotalPages(data.total_pages)
    } catch (err) {
      if (requestId !== loadAllRequestId.current) return
      setLoadError(extractErrorMessage(err, 'Failed to load expenses. Please try again.'))
    } finally {
      if (requestId === loadAllRequestId.current) setLoading(false)
    }
  }

  useEffect(() => {
    loadAll()
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [page, categoryFilter, searchQuery, dateFrom, dateTo])

  // Re-subscribed whenever loadAll's own inputs change, so the handler
  // always refetches the page/filters actually being viewed rather than a
  // stale snapshot from whenever this effect first ran - see dataChangeBus.js.
  useEffect(() => {
    return onDataChanged('expense', loadAll)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [page, categoryFilter, searchQuery, dateFrom, dateTo])

  function openCreateModal() {
    setEditingExpense(null)
    setFormError('')
    setModalMode('create')
  }

  function openEditModal(expense) {
    setEditingExpense(expense)
    setFormError('')
    setModalMode('edit')
  }

  function closeModal() {
    setModalMode(null)
    setEditingExpense(null)
    setFormError('')
  }

  async function handleSubmit(values) {
    setSubmitting(true)
    setFormError('')
    try {
      const payload = buildPayload(values)
      if (modalMode === 'edit') {
        // user_id intentionally omitted - PUT is a partial update, so the
        // original recorder is preserved rather than reassigned to whoever
        // happens to be editing.
        const updated = await updateExpense(editingExpense.id, payload)
        setExpenses((prev) => prev.map((e) => (e.id === updated.id ? updated : e)))
      } else {
        await createExpense({ ...payload, user_id: user.id })
        // A new expense may or may not land on the currently viewed page -
        // refetch rather than guess by splicing local state.
        await loadAll()
      }
      closeModal()
    } catch (err) {
      setFormError(
        extractErrorMessage(err, 'Failed to save expense. Please check the form and try again.')
      )
    } finally {
      setSubmitting(false)
    }
  }

  async function handleDeleteConfirm() {
    setDeleting(true)
    try {
      await deleteExpense(deleteTarget.id)
      // Deleting changes the page's composition and total count - refetch
      // rather than splice local state, so pagination stays accurate.
      await loadAll()
      setDeleteTarget(null)
    } catch (err) {
      setLoadError(extractErrorMessage(err, 'Failed to delete expense. Please try again.'))
      setDeleteTarget(null)
    } finally {
      setDeleting(false)
    }
  }

  return (
    <AppLayout title="Expenses" subtitle="Spending">
      <div className="space-y-6">
        <div className="flex items-center justify-between">
          <div className="flex items-center gap-2.5">
            <p className="text-sm text-slate-500">
              {loading ? 'Loading…' : `${total} expense${total === 1 ? '' : 's'}`}
            </p>
            {!canMutate && (
              <span className="inline-flex items-center gap-1.5 rounded-full bg-amber-50 px-2.5 py-1 text-xs font-medium text-amber-700 ring-1 ring-inset ring-amber-600/20">
                <span className="h-1.5 w-1.5 rounded-full bg-amber-500" />
                View only
              </span>
            )}
          </div>
          {canMutate && (
            <button
              type="button"
              onClick={openCreateModal}
              disabled={loading}
              className="flex items-center gap-2 rounded-lg bg-accent-600 px-4 py-2.5 text-sm font-semibold text-white transition-colors hover:bg-accent-700 disabled:cursor-not-allowed disabled:opacity-60"
            >
              <Plus size={18} />
              New Expense
            </button>
          )}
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

        <div className="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm">
          <div className="mb-4 flex items-center gap-2.5">
            <div className="flex h-8 w-8 shrink-0 items-center justify-center rounded-lg bg-slate-100 text-slate-500">
              <SlidersHorizontal size={15} />
            </div>
            <h2 className="text-sm font-semibold text-slate-900">Filters</h2>
          </div>

          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
            <div>
              <label htmlFor="filter_search" className={labelClasses}>
                Search
              </label>
              <div className="relative mt-1.5">
                <Search
                  size={16}
                  className="pointer-events-none absolute top-1/2 left-3 -translate-y-1/2 text-slate-400"
                />
                <input
                  id="filter_search"
                  type="text"
                  value={searchInput}
                  onChange={(event) => setSearchInput(event.target.value)}
                  placeholder="Search description or category…"
                  className={`${inputClasses} pl-9`}
                />
              </div>
            </div>

            <div>
              <label htmlFor="filter_category" className={labelClasses}>
                Category
              </label>
              <input
                id="filter_category"
                value={categoryInput}
                onChange={(event) => setCategoryInput(event.target.value)}
                className={`mt-1.5 ${inputClasses}`}
                placeholder="Search category…"
              />
            </div>

            <div>
              <label htmlFor="filter_date_from" className={labelClasses}>
                From
              </label>
              <input
                id="filter_date_from"
                type="date"
                disabled={loading}
                value={dateFrom}
                onChange={(event) => setDateFrom(event.target.value)}
                className={`mt-1.5 ${inputClasses} disabled:cursor-not-allowed disabled:bg-slate-50`}
              />
            </div>

            <div>
              <label htmlFor="filter_date_to" className={labelClasses}>
                To
              </label>
              <input
                id="filter_date_to"
                type="date"
                disabled={loading}
                value={dateTo}
                onChange={(event) => setDateTo(event.target.value)}
                className={`mt-1.5 ${inputClasses} disabled:cursor-not-allowed disabled:bg-slate-50`}
              />
            </div>
          </div>
        </div>

        <div className="overflow-hidden rounded-2xl border border-slate-200 bg-white shadow-sm">
          <div className="overflow-x-auto">
            <table className="w-full text-left text-sm">
              <thead className="border-b border-slate-200 bg-slate-50 text-xs font-medium tracking-wide text-slate-500 uppercase">
                <tr>
                  <th className="px-4 py-3">Description</th>
                  <th className="px-4 py-3">Category</th>
                  <th className="px-4 py-3 text-right">Amount</th>
                  <th className="px-4 py-3">Date</th>
                  <th className="px-4 py-3">Recorded by</th>
                  {canMutate && <th className="px-4 py-3 text-right">Actions</th>}
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {loading &&
                  Array.from({ length: 8 }).map((_, index) => (
                    <tr key={index} className="animate-pulse">
                      <td className="px-4 py-3.5">
                        <div className="h-3.5 w-32 rounded-full bg-slate-200" />
                      </td>
                      <td className="px-4 py-3.5">
                        <div className="h-3.5 w-20 rounded-full bg-slate-200" />
                      </td>
                      <td className="px-4 py-3.5">
                        <div className="ml-auto h-3.5 w-14 rounded-full bg-slate-200" />
                      </td>
                      <td className="px-4 py-3.5">
                        <div className="h-3.5 w-20 rounded-full bg-slate-200" />
                      </td>
                      <td className="px-4 py-3.5">
                        <div className="h-3.5 w-24 rounded-full bg-slate-200" />
                      </td>
                      {canMutate && (
                        <td className="px-4 py-3.5">
                          <div className="ml-auto h-3.5 w-16 rounded-full bg-slate-200" />
                        </td>
                      )}
                    </tr>
                  ))}

                {!loading && total === 0 && !loadError && (
                  <tr>
                    <td colSpan={canMutate ? 6 : 5} className="px-4 py-12 text-center text-slate-400">
                      <div className="flex flex-col items-center gap-2">
                        <Inbox size={22} className="text-slate-300" />
                        {categoryFilter || searchQuery || dateFrom || dateTo
                          ? 'No expenses match the selected filters.'
                          : 'No expenses yet. Click “New Expense” to add one.'}
                      </div>
                    </td>
                  </tr>
                )}

                {!loading &&
                  expenses.map((expense) => (
                    <tr key={expense.id} className="transition-colors hover:bg-slate-50">
                      <td className="px-4 py-3.5 font-medium text-slate-900">{expense.description}</td>
                      <td className="px-4 py-3.5 text-slate-600">{expense.category}</td>
                      <td className="px-4 py-3.5 text-right font-semibold text-slate-900 tabular-nums">
                        {formatCurrency(expense.amount)}
                      </td>
                      <td className="px-4 py-3.5 text-slate-600">{formatDate(expense.expense_date)}</td>
                      <td className="px-4 py-3.5 text-slate-600">
                        {expense.user_name || (expense.user_id ? `User #${expense.user_id}` : '-')}
                      </td>
                      {canMutate && (
                        <td className="px-4 py-3.5">
                          <div className="flex items-center justify-end gap-1">
                            <button
                              type="button"
                              onClick={() => openEditModal(expense)}
                              aria-label={`Edit ${expense.description}`}
                              className="rounded-lg p-2 text-slate-500 transition-colors hover:bg-slate-100 hover:text-slate-700"
                            >
                              <Pencil size={16} />
                            </button>
                            <button
                              type="button"
                              onClick={() => setDeleteTarget(expense)}
                              aria-label={`Delete ${expense.description}`}
                              className="rounded-lg p-2 text-slate-500 transition-colors hover:bg-red-50 hover:text-red-600"
                            >
                              <Trash2 size={16} />
                            </button>
                          </div>
                        </td>
                      )}
                    </tr>
                  ))}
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
        <ExpenseModal
          title={modalMode === 'edit' ? 'Edit expense' : 'New expense'}
          initialValues={modalMode === 'edit' ? expenseToFormValues(editingExpense) : EMPTY_FORM}
          submitting={submitting}
          error={formError}
          onSubmit={handleSubmit}
          onClose={closeModal}
        />
      )}

      {deleteTarget && (
        <ConfirmDeleteDialog
          expense={deleteTarget}
          submitting={deleting}
          onConfirm={handleDeleteConfirm}
          onCancel={() => setDeleteTarget(null)}
        />
      )}
    </AppLayout>
  )
}
