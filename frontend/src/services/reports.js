import api from '../api/client'

// Aggregate-only (total + category breakdown) - no itemized rows. Available
// to every authenticated role, unlike listExpenses() (services/expenses.js),
// which is restricted to business_owner/financial_analyst.
export const getExpenseSummary = (params) =>
  api.get('/reports/expense-summary', { params }).then((res) => res.data)

// Every currently-unpaid sale bucketed by days overdue - not scoped to
// Reports.jsx's own date-range picker (it's inherently a live snapshot, same
// "not scoped to date range" treatment the Inventory report already gets).
export const getAgingReport = () => api.get('/reports/aging').then((res) => res.data)

// Every currently-unpaid, non-cancelled purchase order bucketed by days
// since ordered - the accounts-payable counterpart to getAgingReport
// above. Unlike that one, this is restricted server-side to roles that can
// already see purchase orders (not sales_manager).
export const getPayableReport = () => api.get('/reports/payable').then((res) => res.data)
