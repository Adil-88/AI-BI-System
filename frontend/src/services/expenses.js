import api from '../api/client'

export const listExpenses = (params) => api.get('/expenses', { params }).then((res) => res.data)

export const getExpense = (id) => api.get(`/expenses/${id}`).then((res) => res.data)

export const createExpense = (payload) => api.post('/expenses', payload).then((res) => res.data)

export const updateExpense = (id, payload) =>
  api.put(`/expenses/${id}`, payload).then((res) => res.data)

export const deleteExpense = (id) => api.delete(`/expenses/${id}`).then((res) => res.data)
