/**
 * frontend/src/components/InputBar.jsx
 * Bottom input area with text field, live microphone recording,
 * audio file upload, and image upload buttons.
 */

import { useState, useRef, useEffect } from 'react'
import { Send, Mic, Square, Upload, Image, Loader2 } from 'lucide-react'

export default function InputBar({ onSendText, onSendAudio, onSendImage, isLoading }) {
  const [query, setQuery]             = useState('')
  const [isRecording, setIsRecording] = useState(false)
  const [recordSecs, setRecordSecs]   = useState(0)

  const audioInputRef   = useRef(null)
  const imageInputRef   = useRef(null)
  const mediaRecorder   = useRef(null)
  const audioChunks     = useRef([])
  const timerRef        = useRef(null)

  useEffect(() => {
    return () => {
      if (timerRef.current) clearInterval(timerRef.current)
      if (mediaRecorder.current && mediaRecorder.current.state === 'recording') {
        mediaRecorder.current.stop()
      }
    }
  }, [])

  const handleSubmit = (e) => {
    e.preventDefault()
    if (!query.trim() || isLoading) return
    onSendText(query)
    setQuery('')
  }

  const handleKeyDown = (e) => {
    if (e.key === 'Enter' && !e.shiftKey) {
      handleSubmit(e)
    }
  }

  const toggleRecording = async () => {
    if (isRecording) {
      mediaRecorder.current?.stop()
      return
    }
    if (!navigator.mediaDevices?.getUserMedia) {
      audioInputRef.current?.click()
      return
    }
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true })
      const mimeType = MediaRecorder.isTypeSupported('audio/webm') ? 'audio/webm' : ''
      const recorder = mimeType ? new MediaRecorder(stream, { mimeType }) : new MediaRecorder(stream)
      audioChunks.current = []

      recorder.ondataavailable = (e) => {
        if (e.data.size > 0) audioChunks.current.push(e.data)
      }

      recorder.onstop = () => {
        stream.getTracks().forEach((t) => t.stop())
        if (timerRef.current) clearInterval(timerRef.current)
        setIsRecording(false)
        setRecordSecs(0)

        const blob = new Blob(audioChunks.current, { type: recorder.mimeType || 'audio/webm' })
        if (blob.size > 0) {
          const ext = (recorder.mimeType || '').includes('ogg') ? 'ogg' : 'webm'
          const file = new File([blob], `voice-query.${ext}`, { type: blob.type })
          onSendAudio(file)
        }
      }

      mediaRecorder.current = recorder
      recorder.start()
      setIsRecording(true)
      setRecordSecs(0)
      timerRef.current = setInterval(() => setRecordSecs((s) => s + 1), 1000)
    } catch {
      // Fallback to file picker if mic permission denied or unavailable
      audioInputRef.current?.click()
    }
  }

  const handleAudioChange = (e) => {
    const file = e.target.files?.[0]
    if (file) {
      onSendAudio(file)
      e.target.value = ''
    }
  }

  const handleImageChange = (e) => {
    const file = e.target.files?.[0]
    if (file) {
      onSendImage(file)
      e.target.value = ''
    }
  }

  return (
    <form
      onSubmit={handleSubmit}
      className="flex items-end gap-2 bg-white border-t border-gray-200 p-3"
    >
      {/* Hidden file inputs */}
      <input
        ref={audioInputRef}
        type="file"
        accept="audio/*,.m4a,.mp3,.wav,.ogg,.webm"
        className="hidden"
        onChange={handleAudioChange}
      />
      <input
        ref={imageInputRef}
        type="file"
        accept="image/*"
        className="hidden"
        onChange={handleImageChange}
      />

      {/* Live microphone recording button */}
      <button
        type="button"
        disabled={isLoading}
        onClick={toggleRecording}
        title={isRecording ? `Stop recording (${recordSecs}s)` : 'Record voice question'}
        className={`p-2.5 rounded-xl transition-colors disabled:opacity-40 flex items-center gap-1 ${
          isRecording
            ? 'bg-red-100 text-red-600 animate-pulse'
            : 'text-gray-500 hover:text-fcit-blue hover:bg-blue-50'
        }`}
      >
        {isRecording ? <Square size={18} /> : <Mic size={20} />}
        {isRecording && <span className="text-xs font-medium">{recordSecs}s</span>}
      </button>

      {/* Audio file upload button */}
      <button
        type="button"
        disabled={isLoading || isRecording}
        onClick={() => audioInputRef.current?.click()}
        title="Upload audio file"
        className="p-2.5 rounded-xl text-gray-500 hover:text-fcit-blue hover:bg-blue-50 transition-colors disabled:opacity-40"
      >
        <Upload size={19} />
      </button>

      {/* Image upload button */}
      <button
        type="button"
        disabled={isLoading || isRecording}
        onClick={() => imageInputRef.current?.click()}
        title="Upload image (OCR)"
        className="p-2.5 rounded-xl text-gray-500 hover:text-fcit-blue hover:bg-blue-50 transition-colors disabled:opacity-40"
      >
        <Image size={20} />
      </button>

      {/* Text area */}
      <textarea
        rows={1}
        value={query}
        onChange={(e) => setQuery(e.target.value)}
        onKeyDown={handleKeyDown}
        placeholder={isRecording ? 'Recording voice... click stop to send' : 'Ask anything about FCIT in English or Roman Urdu...'}
        disabled={isLoading || isRecording}
        className="flex-1 resize-none rounded-xl border border-gray-300 px-3.5 py-2.5 text-sm focus:outline-none focus:ring-2 focus:ring-fcit-blue/40 focus:border-fcit-blue max-h-32 overflow-y-auto disabled:bg-gray-50"
      />

      {/* Send button */}
      <button
        type="submit"
        disabled={!query.trim() || isLoading || isRecording}
        className="p-2.5 rounded-xl bg-fcit-blue text-white hover:bg-blue-900 transition-colors disabled:opacity-40"
      >
        {isLoading ? <Loader2 size={20} className="animate-spin" /> : <Send size={20} />}
      </button>
    </form>
  )
}
