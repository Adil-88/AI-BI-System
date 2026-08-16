import api from '../api/client'

export const listServices = (params) => api.get('/services', { params }).then((res) => res.data)

export const getService = (id) => api.get(`/services/${id}`).then((res) => res.data)

export const createService = (payload) => api.post('/services', payload).then((res) => res.data)

export const updateService = (id, payload) =>
  api.put(`/services/${id}`, payload).then((res) => res.data)

export const deleteService = (id) => api.delete(`/services/${id}`).then((res) => res.data)
