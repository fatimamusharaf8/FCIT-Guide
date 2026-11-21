/**
 * frontend/src/hooks/useChat.js
 * Custom hook that manages the chat session state.
 * Handles: message list, loading state, session ID, errors.
 */

import { useState, useCallback, useRef } from 'react'
import { sendTextQuery, sendAudioQuery, sendImageQuery } from '../services/api'

const SESSION_KEY = 'fcit_session_id'

function getOrCreateSessionId() {
  let id = sessionStorage.getItem(SESSION_KEY)
  if (!id) {
    id = crypto.randomUUID()
    sessionStorage.setItem(SESSION_KEY, id)
  }
  return id
}

export function useChat() {
  const [messages, setMessages] = useState([
    {
      id: 'welcome',
      role: 'assistant',
      content:
        '👋 **Assalam-o-Alaikum!** I am **FCIT Guide**, your official information assistant for the Faculty of Computing and Information Technology, University of the Punjab.\n\n' +
        'You can ask me about:\n' +
        '- 🎓 Degree programs (BS, MPhil, PhD)\n' +
        '- 📋 Admission requirements & eligibility\n' +
        '- 💰 Fee structures\n' +
        '- 👨‍🏫 Faculty & departments\n' +
        '- 📅 Academic calendar\n\n' +
        'Ask in **English** or **Roman Urdu**. You can also upload an **audio** or **image**.',
      sources: [],
    }
  ])
  const [isLoading, setIsLoading] = useState(false)
  const [error, setError]         = useState(null)
  const sessionId = useRef(getOrCreateSessionId())

  const addMessage = (role, content, sources = [], extra = {}) => {
    const msg = { id: crypto.randomUUID(), role, content, sources, ...extra }
    setMessages(prev => [...prev, msg])
    return msg
  }

  const sendText = useCallback(async (query) => {
    if (!query.trim()) return
    setError(null)
    const historyPayload = messages
      .filter(m => m.id !== 'welcome')
      .slice(-10)
      .map(m => ({ role: m.role, content: m.content }))

    addMessage('user', query)
    setIsLoading(true)
    try {
      const data = await sendTextQuery(query, sessionId.current, historyPayload)
      addMessage('assistant', data.answer, data.sources, { retrieved: data.retrieved_chunks })
    } catch (err) {
      setError(err.message)
      addMessage('assistant', '⚠️ ' + err.message, [])
    } finally {
      setIsLoading(false)
    }
  }, [messages])

  const sendAudio = useCallback(async (audioFile) => {
    setError(null)
    addMessage('user', `🎙️ Audio: ${audioFile.name}`)
    setIsLoading(true)
    try {
      const data = await sendAudioQuery(audioFile, sessionId.current)
      addMessage('user', `📝 Transcribed: "${data.transcribed_text}"`)
      addMessage('assistant', data.answer, data.sources)
    } catch (err) {
      setError(err.message)
      addMessage('assistant', '⚠️ ' + err.message, [])
    } finally {
      setIsLoading(false)
    }
  }, [messages])

  const sendImage = useCallback(async (imageFile) => {
    setError(null)
    addMessage('user', `🖼️ Image: ${imageFile.name}`)
    setIsLoading(true)
    try {
      const data = await sendImageQuery(imageFile, sessionId.current)
      addMessage('user', `📝 Extracted text: "${data.extracted_text}"`)
      addMessage('assistant', data.answer, data.sources)
    } catch (err) {
      setError(err.message)
      addMessage('assistant', '⚠️ ' + err.message, [])
    } finally {
      setIsLoading(false)
    }
  }, [messages])

  const clearMessages = useCallback(() => {
    setMessages([])
    setError(null)
  }, [])

  return { messages, isLoading, error, sendText, sendAudio, sendImage, clearMessages }
}
