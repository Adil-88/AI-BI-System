import api from '../api/client'

export const listSuppliers = (params) => api.get('/suppliers', { params }).then((res) => res.data)

export const getSupplier = (id) => api.get(`/suppliers/${id}`).then((res) => res.data)

export const getSupplierSummary = (id) => api.get(`/suppliers/${id}/summary`).then((res) => res.data)

export const createSupplier = (payload) => api.post('/suppliers', payload).then((res) => res.data)

export const updateSupplier = (id, payload) =>
  api.put(`/suppliers/${id}`, payload).then((res) => res.data)

export const deleteSupplier = (id) => api.delete(`/suppliers/${id}`).then((res) => res.data)
