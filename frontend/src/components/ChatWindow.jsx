/**
 * frontend/src/components/ChatWindow.jsx
 * Scrollable message list that auto-scrolls to the latest message.
 */

import { useEffect, useRef } from 'react'
import MessageBubble from './MessageBubble'
import { Loader2 } from 'lucide-react'

export default function ChatWindow({ messages, isLoading }) {
  const bottomRef = useRef(null)

  // Auto-scroll to bottom whenever messages change
  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: 'smooth' })
  }, [messages, isLoading])

  return (
    <div className="flex-1 overflow-y-auto chat-scroll p-4 space-y-1">
      {messages.map((msg) => (
        <MessageBubble key={msg.id} message={msg} />
      ))}

      {/* Typing indicator while loading */}
      {isLoading && (
        <div className="flex justify-start mb-4">
          <div className="w-8 h-8 rounded-full bg-fcit-blue flex items-center justify-center text-white text-xs font-bold mr-2 flex-shrink-0">
            FG
          </div>
          <div className="bg-white border border-gray-100 shadow-sm rounded-2xl rounded-tl-sm px-4 py-3">
            <Loader2 size={16} className="animate-spin text-gray-400" />
          </div>
        </div>
      )}

      <div ref={bottomRef} />
    </div>
  )
}
