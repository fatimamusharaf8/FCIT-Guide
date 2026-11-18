/**
 * frontend/src/App.jsx
 * Root application component.
 * Composes: Header + ChatWindow + InputBar
 */

import { GraduationCap } from 'lucide-react'
import ChatWindow from './components/ChatWindow'
import InputBar from './components/InputBar'
import { useChat } from './hooks/useChat'

export default function App() {
  const { messages, isLoading, error, sendText, sendAudio, sendImage } = useChat()

  return (
    <div className="flex flex-col h-screen max-w-3xl mx-auto">
      {/* ── Header ──────────────────────────────────────────── */}
      <header className="bg-fcit-blue text-white px-4 py-3 flex items-center gap-3 shadow-md">
        <GraduationCap size={28} />
        <div>
          <h1 className="text-lg font-bold leading-tight">FCIT Guide</h1>
          <p className="text-xs text-blue-200">
            Faculty of Computing &amp; IT, University of the Punjab
          </p>
        </div>
        <div className="ml-auto flex items-center gap-1">
          <span className="w-2 h-2 rounded-full bg-green-400 animate-pulse" />
          <span className="text-xs text-blue-200">Online</span>
        </div>
      </header>

      {/* ── Global error banner ──────────────────────────────── */}
      {error && (
        <div className="bg-red-50 border-b border-red-200 text-red-700 text-xs px-4 py-2">
          ⚠️ {error}
        </div>
      )}

      {/* ── Chat messages ────────────────────────────────────── */}
      <ChatWindow messages={messages} isLoading={isLoading} />

      {/* ── Input bar ────────────────────────────────────────── */}
      <InputBar
        onSendText={sendText}
        onSendAudio={sendAudio}
        onSendImage={sendImage}
        isLoading={isLoading}
      />
    </div>
  )
}
