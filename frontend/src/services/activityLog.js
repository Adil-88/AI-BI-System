import api from '../api/client'

export const listActivityLog = (params = {}) =>
  api.get('/activity-log', { params }).then((res) => res.data)
