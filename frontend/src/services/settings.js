import api from '../api/client'

export const getBusinessSettings = () => api.get('/settings/business').then((res) => res.data)

export const updateBusinessSettings = (payload) =>
  api.put('/settings/business', payload).then((res) => res.data)
