import { Play, Repeat1, Star } from 'lucide-react'
import { cn, formatTime } from '@/lib/utils'
import { usePlayerStore } from '@/features/player/playerStore'
import { seekToCueId } from '@/features/player/playerActions'

interface TimestampButtonProps {
  cueId: string
  startMs?: number | null
  verified?: boolean
  size?: 'sm' | 'md'
}

export function TimestampButton({ cueId, startMs, verified, size = 'sm' }: TimestampButtonProps) {
  if (!verified || startMs === null || startMs === undefined) return null
  return (
    <button
      type="button"
      onClick={(event) => {
        event.stopPropagation()
        seekToCueId(cueId, { flash: true })
      }}
      title={`跳到原句（${cueId}）`}
      className={cn(
        'inline-flex items-center gap-1 rounded-full bg-accent-soft font-mono font-medium text-accent-deep transition hover:bg-accent hover:text-white',
        size === 'sm' ? 'px-2 py-0.5 text-[11px]' : 'px-2.5 py-1 text-xs',
      )}
    >
      <Play className="size-2.5 fill-current" />
      {formatTime(startMs)}
    </button>
  )
}

interface LoopCueButtonProps {
  cueId: string
  startMs?: number | null
  verified?: boolean
}

export function LoopCueButton({ cueId, startMs, verified }: LoopCueButtonProps) {
  if (!verified || startMs === null || startMs === undefined) return null
  return (
    <button
      type="button"
      onClick={(event) => {
        event.stopPropagation()
        const ok = seekToCueId(cueId, { play: true, flash: true })
        if (ok) {
          const store = usePlayerStore.getState()
          store.setLoopCue(true)
        }
      }}
      title="循环此句"
      aria-label="循环此句"
      className="inline-flex size-7 items-center justify-center rounded-full text-ink-faint transition hover:bg-ink/[0.06] hover:text-accent"
    >
      <Repeat1 className="size-3.5" />
    </button>
  )
}

interface FavoriteButtonProps {
  active: boolean
  onToggle: () => void
  label?: string
  className?: string
}

export function FavoriteButton({ active, onToggle, label, className }: FavoriteButtonProps) {
  return (
    <button
      type="button"
      onClick={(event) => {
        event.stopPropagation()
        onToggle()
      }}
      aria-pressed={active}
      title={active ? '取消收藏' : '收藏'}
      className={cn(
        'inline-flex items-center gap-1 rounded-full text-xs transition',
        label ? 'px-2.5 py-1' : 'size-7 justify-center',
        active
          ? 'bg-amber/12 text-amber'
          : 'text-ink-faint hover:bg-ink/[0.06] hover:text-ink',
        className,
      )}
    >
      <Star className={cn('size-3.5', active && 'fill-current')} />
      {label && <span>{active ? '已收藏' : label}</span>}
    </button>
  )
}
