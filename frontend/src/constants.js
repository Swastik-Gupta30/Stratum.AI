const API_BASE = import.meta.env.VITE_API_URL || 'http://localhost:8000'
const WS_BASE = import.meta.env.VITE_WS_URL || 'ws://localhost:8000'

export const API = {
  events: () => `${API_BASE}/api/v1/events/`,
  eventStatus: (id) => `${API_BASE}/api/v1/events/${id}/status`,
  eventReview: (id) => `${API_BASE}/api/v1/events/${id}/review`,
  eventApprove: (id) => `${API_BASE}/api/v1/events/${id}/approve`,
  ingest: () => `${API_BASE}/api/v1/ingest/disclosure`,
  ingestStatus: (taskId) => `${API_BASE}/api/v1/ingest/status/${taskId}`,
  ws: (id) => `${WS_BASE}/api/v1/ws/events/${id}`,
  configEventTypes: () => `${API_BASE}/api/v1/config/event-types`
}

export const STATUS_COLORS = {
  INGESTED: 'var(--text-secondary)',
  PROCESSING: 'var(--accent-blue)',
  HUMAN_REVIEW: 'var(--accent-yellow)',
  COMPLETED: 'var(--accent-green)',
  FAILED: 'var(--accent-red)'
}

export const FLAG_COLORS = {
  CRITICAL: 'var(--accent-red)',
  WARNING: 'var(--accent-yellow)',
  INFO: 'var(--accent-blue)'
}
