import api from '../api/client'

export const listUsers = (params) => api.get('/users', { params }).then((res) => res.data)

// Wraps the same POST /api/auth/register the backend already exposes -
// there's no separate "create user" endpoint, registration itself is now
// locked down to business_owner callers only.
export const createUser = (payload) => api.post('/auth/register', payload).then((res) => res.data)

export const updateUser = (id, payload) => api.put(`/users/${id}`, payload).then((res) => res.data)

export const deactivateUser = (id) => api.put(`/users/${id}/deactivate`, {}).then((res) => res.data)

export const reactivateUser = (id) => api.put(`/users/${id}/reactivate`, {}).then((res) => res.data)

export const resetUserPassword = (id) => api.put(`/users/${id}/reset-password`, {}).then((res) => res.data)
