/**
 * frontend/src/components/SourceCard.jsx
 * Compact card showing a retrieved source.
 */

import { ExternalLink } from 'lucide-react'

export default function SourceCard({ source }) {
  return (
    <a
      href={source.url}
      target="_blank"
      rel="noopener noreferrer"
      className="flex items-center gap-2 bg-blue-50 hover:bg-blue-100 border border-blue-200 rounded-lg px-3 py-1.5 text-xs text-blue-700 transition-colors"
    >
      <ExternalLink size={12} className="flex-shrink-0" />
      <span className="truncate font-medium">{source.title || source.url}</span>
      <span className="ml-auto text-blue-500 flex-shrink-0">
        {Math.round(source.score * 100)}%
      </span>
    </a>
  )
}
