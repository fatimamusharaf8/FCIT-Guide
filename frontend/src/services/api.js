/**
 * frontend/src/services/api.js
 * Thin wrapper around the FCIT Guide backend API.
 */

const BASE_URL = import.meta.env.VITE_API_BASE_URL || 'http://localhost:8000'

/**
 * Send a text query to the RAG chatbot.
 * @param {string} query
 * @param {string|null} sessionId
 * @returns {Promise<{answer, sources, language, session_id, retrieved_chunks}>}
 */
export async function sendTextQuery(query, sessionId = null, history = []) {
  const res = await fetch(`${BASE_URL}/api/chat`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ query, session_id: sessionId, history }),
  })
  if (!res.ok) {
    const err = await res.json().catch(() => ({}))
    throw new Error(err.detail || `API error ${res.status}`)
  }
  return res.json()
}

/**
 * Send an audio file for transcription + RAG.
 * @param {File} audioFile
 * @param {string|null} sessionId
 */
export async function sendAudioQuery(audioFile, sessionId = null) {
  const form = new FormData()
  form.append('audio_file', audioFile)
  if (sessionId) form.append('session_id', sessionId)

  const res = await fetch(`${BASE_URL}/api/audio`, { method: 'POST', body: form })
  if (!res.ok) {
    const err = await res.json().catch(() => ({}))
    throw new Error(err.detail || `API error ${res.status}`)
  }
  return res.json()
}

/**
 * Send an image file for OCR + RAG.
 * @param {File} imageFile
 * @param {string|null} sessionId
 */
export async function sendImageQuery(imageFile, sessionId = null) {
  const form = new FormData()
  form.append('image_file', imageFile)
  if (sessionId) form.append('session_id', sessionId)

  const res = await fetch(`${BASE_URL}/api/image`, { method: 'POST', body: form })
  if (!res.ok) {
    const err = await res.json().catch(() => ({}))
    throw new Error(err.detail || `API error ${res.status}`)
  }
  return res.json()
}

/**
 * Health check
 */
export async function checkHealth() {
  const res = await fetch(`${BASE_URL}/api/health`)
  return res.json()
}
