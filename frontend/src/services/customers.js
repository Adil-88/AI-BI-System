import api from '../api/client'

export const listCustomers = (params) => api.get('/customers', { params }).then((res) => res.data)

export const getCustomer = (id) => api.get(`/customers/${id}`).then((res) => res.data)

export const getCustomerSummary = (id) => api.get(`/customers/${id}/summary`).then((res) => res.data)

export const createCustomer = (payload) => api.post('/customers', payload).then((res) => res.data)

export const updateCustomer = (id, payload) =>
  api.put(`/customers/${id}`, payload).then((res) => res.data)

export const deleteCustomer = (id) => api.delete(`/customers/${id}`).then((res) => res.data)
