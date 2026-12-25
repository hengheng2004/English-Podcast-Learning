import { Pause, Play, SkipBack, SkipForward } from 'lucide-react'
import { cn } from '@/lib/utils'
import { usePlayerStore } from './playerStore'
import { nextCue, prevCue, togglePlay } from './playerActions'

interface MiniPlayerProps {
  title: string
  onOpenLyrics?: () => void
  hidden?: boolean
}

/** Mobile-only bottom bar: keeps playback controls and the current line visible on the notes tab. */
export function MiniPlayer({ title, onOpenLyrics, hidden }: MiniPlayerProps) {
  const isPlaying = usePlayerStore((s) => s.isPlaying)
  const cues = usePlayerStore((s) => s.cues)
  const active = usePlayerStore((s) => s.activeCueIndex)
  if (!cues.length && !title) return null
  const cue = cues[Math.max(0, active)]

  return (
    <div
      className={cn(
        'fixed inset-x-3 bottom-3 z-40 lg:hidden',
        hidden && 'hidden',
      )}
      style={{ paddingBottom: 'env(safe-area-inset-bottom)' }}
    >
      <div
        data-testid="mini-player"
        className="flex items-center gap-2 rounded-2xl border border-white/10 bg-[#17161c]/95 px-3 py-2.5 text-white shadow-[0_18px_40px_-16px_rgba(0,0,0,0.6)] backdrop-blur-xl"
      >
        <button
          type="button"
          onClick={onOpenLyrics}
          className="min-w-0 flex-1 text-left"
          aria-label="查看字幕"
        >
          <div className="truncate font-serif text-[13px] leading-snug text-white/90">
            {cue ? cue.text : title}
          </div>
          <div className="mt-0.5 font-mono text-[10px] tracking-wide text-white/40">
            {cue ? `第 ${cue.index} / ${cues.length} 句${isPlaying ? ' · 播放中' : ''}` : '转写完成后即可跟读'}
          </div>
        </button>
        <button type="button" className="ctrl-btn size-8" onClick={prevCue} aria-label="上一句">
          <SkipBack className="size-4 fill-current" />
        </button>
        <button
          type="button"
          onClick={togglePlay}
          className="inline-flex size-10 items-center justify-center rounded-full bg-[#fff8ec] text-[#1b1712] transition active:scale-95"
          aria-label={isPlaying ? '暂停' : '播放'}
        >
          {isPlaying ? <Pause className="size-4.5 fill-current" /> : <Play className="ml-0.5 size-4.5 fill-current" />}
        </button>
        <button type="button" className="ctrl-btn size-8" onClick={nextCue} aria-label="下一句">
          <SkipForward className="size-4 fill-current" />
        </button>
      </div>
    </div>
  )
}
