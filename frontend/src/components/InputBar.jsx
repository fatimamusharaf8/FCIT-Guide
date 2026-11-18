/**
 * frontend/src/components/InputBar.jsx
 * Bottom input area with text field + audio upload + image upload buttons.
 */

import { useState, useRef } from 'react'
import { Send, Mic, Image, Loader2 } from 'lucide-react'

export default function InputBar({ onSendText, onSendAudio, onSendImage, isLoading }) {
  const [query, setQuery]       = useState('')
  const audioInputRef           = useRef(null)
  const imageInputRef           = useRef(null)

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
        accept="audio/*"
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

      {/* Audio button */}
      <button
        type="button"
        disabled={isLoading}
        onClick={() => audioInputRef.current?.click()}
        title="Upload audio"
        className="p-2.5 rounded-xl text-gray-500 hover:text-fcit-blue hover:bg-blue-50 transition-colors disabled:opacity-40"
      >
        <Mic size={20} />
      </button>

      {/* Image button */}
      <button
        type="button"
        disabled={isLoading}
        onClick={() => imageInputRef.current?.click()}
        title="Upload image"
        className="p-2.5 rounded-xl text-gray-500 hover:text-fcit-blue hover:bg-blue-50 transition-colors disabled:opacity-40"
      >
        <Image size={20} />
      </button>

      {/* Text area */}
      <textarea
        value={query}
        onChange={(e) => setQuery(e.target.value)}
        onKeyDown={handleKeyDown}
        placeholder="Ask about FCIT programs, admissions, fees… (English or Roman Urdu)"
        disabled={isLoading}
        rows={1}
        className="flex-1 resize-none rounded-xl border border-gray-300 focus:border-fcit-blue focus:ring-1 focus:ring-fcit-blue px-4 py-2.5 text-sm outline-none disabled:opacity-50 max-h-32 overflow-y-auto"
        style={{ lineHeight: '1.5' }}
      />

      {/* Send button */}
      <button
        type="submit"
        disabled={!query.trim() || isLoading}
        className="p-2.5 rounded-xl bg-fcit-blue text-white hover:bg-blue-900 transition-colors disabled:opacity-40 disabled:cursor-not-allowed"
      >
        {isLoading ? <Loader2 size={20} className="animate-spin" /> : <Send size={20} />}
      </button>
    </form>
  )
}
