import { useEffect, useRef } from 'react'
import {
  AlertTriangle,
  Mic,
  MousePointer2,
  Pause,
  Play,
  Repeat,
  Repeat1,
  RotateCcw,
  RotateCw,
  SkipBack,
  SkipForward,
  Star,
} from 'lucide-react'
import { cn } from '@/lib/utils'
import { PLAYBACK_RATES } from '@/lib/player'
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuLabel,
  DropdownMenuTrigger,
} from '@/components/ui/dropdown-menu'
import { Segmented } from '@/components/ui/segmented'
import { usePlayerStore, type RepeatPreset, type ShadowWaitMode } from './playerStore'
import {
  nextCue,
  prevCue,
  replayCurrentCue,
  retryPlayback,
  seekBy,
  setAbPoint,
  setRate,
  toggleAbLoop,
  toggleLoopCue,
  togglePlay,
  toggleSelectionMode,
  toggleShadowing,
  toggleWordHighlight,
} from './playerActions'
import { ProgressBar } from './ProgressBar'

const REPEAT_OPTIONS: Array<{ value: string; label: string; title: string }> = [
  { value: '1', label: '1 次', title: '循环 1 次（共播 2 遍）' },
  { value: '3', label: '3 次', title: '循环 3 次' },
  { value: 'infinite', label: '∞', title: '无限循环，直到手动关闭或跳转' },
]

function parseRepeat(value: string): RepeatPreset {
  if (value === 'infinite') return 'infinite'
  return Number(value) === 1 ? 1 : 3
}

function ShadowCountdown() {
  const wait = usePlayerStore((s) => s.shadowWait)
  const textRef = useRef<HTMLSpanElement>(null)
  const barRef = useRef<HTMLDivElement>(null)

  useEffect(() => {
    if (!wait) return
    let raf = 0
    const paint = () => {
      const remaining = Math.max(0, wait.until - Date.now())
      const ratio = wait.totalMs > 0 ? Math.min(1, Math.max(0, remaining / wait.totalMs)) : 0
      if (textRef.current) {
        if (wait.pending === 'stop') textRef.current.textContent = `本节跟读 · 结束倒计时 ${(remaining / 1000).toFixed(1)}s`
        else if (wait.pending === 'next')
          textRef.current.textContent = `跟读中 · 即将进入下一句 ${(remaining / 1000).toFixed(1)}s`
        else
          textRef.current.textContent = `跟读中 · 第 ${wait.playsDone + 1}/${wait.plays} 遍 · ${(remaining / 1000).toFixed(1)}s`
      }
      if (barRef.current) barRef.current.style.transform = `scaleX(${ratio})`
      if (remaining > 0) raf = requestAnimationFrame(paint)
    }
    raf = requestAnimationFrame(paint)
    return () => cancelAnimationFrame(raf)
  }, [wait])

  if (!wait) return null
  return (
    <div className="flex min-w-[190px] flex-1 items-center gap-2">
      <div className="h-1 flex-1 overflow-hidden rounded-full bg-white/12">
        <div ref={barRef} className="h-full origin-left rounded-full bg-[#f7bd78]" style={{ transform: 'scaleX(1)' }} />
      </div>
      <span ref={textRef} className="whitespace-nowrap font-mono text-[11px] text-[#f7d3a6]" />
    </div>
  )
}

interface ControlsProps {
  favoriteCue: boolean
  onToggleFavoriteCue: () => void
  favoriteDisabled?: boolean
}

export function Controls({ favoriteCue, onToggleFavoriteCue, favoriteDisabled }: ControlsProps) {
  const isPlaying = usePlayerStore((s) => s.isPlaying)
  const rate = usePlayerStore((s) => s.rate)
  const loopCue = usePlayerStore((s) => s.loopCue)
  const loopRepeat = usePlayerStore((s) => s.loopRepeat)
  const abLoop = usePlayerStore((s) => s.abLoop)
  const shadowing = usePlayerStore((s) => s.shadowing)
  const wordHighlight = usePlayerStore((s) => s.wordHighlight)
  const shadowWaitMode = usePlayerStore((s) => s.shadowWaitMode)
  const shadowWaitSec = usePlayerStore((s) => s.shadowWaitSec)
  const shadowRatio = usePlayerStore((s) => s.shadowRatio)
  const shadowPlays = usePlayerStore((s) => s.shadowPlays)
  const shadowPlaysDone = usePlayerStore((s) => s.shadowPlaysDone)
  const shadowWait = usePlayerStore((s) => s.shadowWait)
  const selectionMode = usePlayerStore((s) => s.selectionMode)
  const hasCues = usePlayerStore((s) => s.cues.length > 0)
  const durationMs = usePlayerStore((s) => s.durationMs)
  const playbackError = usePlayerStore((s) => s.playbackError)

  return (
    <div className="relative z-10 shrink-0 px-4 pb-4 pt-2 sm:px-6 sm:pb-5">
      {playbackError && (
        <div className="mb-2 flex flex-wrap items-center justify-between gap-2 rounded-xl border border-[#ff9d8a]/25 bg-[#b23a3a]/25 px-3 py-2 text-[11.5px] text-[#ffd3c8]">
          <span className="flex min-w-0 items-center gap-1.5">
            <AlertTriangle className="size-3.5 shrink-0" />
            <span className="min-w-0">{playbackError}</span>
          </span>
          <button
            type="button"
            onClick={retryPlayback}
            className="shrink-0 rounded-full bg-white/12 px-2.5 py-1 font-medium text-white transition hover:bg-white/22"
          >
            重新加载音频
          </button>
        </div>
      )}
      <ProgressBar />

      {/* Transport row */}
      <div className="mt-2 flex items-center justify-between gap-2 sm:gap-3">
        <div className="flex items-center gap-1 sm:w-40">
          <button
            type="button"
            onClick={toggleWordHighlight}
            aria-pressed={wordHighlight}
            title="逐词高亮（Aa）"
            className={cn('mode-chip', wordHighlight && 'is-on')}
          >
            <span className="font-serif text-[13px] font-semibold leading-none">Aa</span>
            <span className="hidden sm:inline">逐词</span>
          </button>
          <button
            type="button"
            onClick={onToggleFavoriteCue}
            disabled={favoriteDisabled || !hasCues}
            aria-pressed={favoriteCue}
            title={favoriteCue ? '取消收藏本句' : '收藏本句'}
            className={cn('ctrl-btn size-8 disabled:opacity-35', favoriteCue && 'text-[#f7bd78]')}
          >
            <Star className={cn('size-[18px]', favoriteCue && 'fill-current')} />
          </button>
        </div>

        <div className="flex items-center gap-0.5 sm:gap-2.5">
          <button type="button" className="ctrl-btn size-9" onClick={prevCue} title="上一句（↑）" aria-label="上一句">
            <SkipBack className="size-[18px] fill-current" />
          </button>
          <button
            type="button"
            className="ctrl-btn hidden size-9 sm:inline-flex"
            onClick={() => seekBy(-5000)}
            title="后退 5 秒（←）"
            aria-label="后退 5 秒"
          >
            <RotateCcw className="size-[18px]" />
          </button>
          <button
            type="button"
            onClick={togglePlay}
            disabled={durationMs <= 0 && !hasCues}
            title={isPlaying ? '暂停（空格）' : '播放（空格）'}
            aria-label={isPlaying ? '暂停' : '播放'}
            data-testid="play-toggle"
            className="mx-1 inline-flex size-12 items-center justify-center rounded-full bg-[#fff8ec] text-[#1b1712] shadow-[0_6px_24px_-6px_rgba(255,248,236,0.5)] transition hover:scale-105 active:scale-95 disabled:opacity-40 sm:size-14"
          >
            {isPlaying ? <Pause className="size-5.5 fill-current sm:size-6" /> : <Play className="ml-0.5 size-5.5 fill-current sm:size-6" />}
          </button>
          <button
            type="button"
            className="ctrl-btn hidden size-9 sm:inline-flex"
            onClick={() => seekBy(5000)}
            title="前进 5 秒（→）"
            aria-label="前进 5 秒"
          >
            <RotateCw className="size-[18px]" />
          </button>
          <button type="button" className="ctrl-btn size-9" onClick={nextCue} title="下一句（↓）" aria-label="下一句">
            <SkipForward className="size-[18px] fill-current" />
          </button>
        </div>

        <div className="flex items-center justify-end gap-1 sm:w-40">
          <button
            type="button"
            className="ctrl-btn hidden size-8 sm:inline-flex"
            onClick={replayCurrentCue}
            title="重播当前句（R）"
            aria-label="重播当前句"
          >
            <RotateCcw className="size-[17px]" />
            <span className="text-[10px] font-medium">句</span>
          </button>
          <DropdownMenu>
            <DropdownMenuTrigger asChild>
              <button
                type="button"
                className="ctrl-btn h-8 px-2.5 font-mono text-xs tabular-nums"
                title="播放速度（[ / ]）"
              >
                {rate}×
              </button>
            </DropdownMenuTrigger>
            <DropdownMenuContent align="end" className="min-w-[9rem]">
              <DropdownMenuLabel>播放速度</DropdownMenuLabel>
              {PLAYBACK_RATES.map((r) => (
                <DropdownMenuItem key={r} onSelect={() => setRate(r)} className={cn(r === rate && 'bg-ink/[0.05] font-medium')}>
                  <span className="font-mono">{r}×</span>
                  {r === 1 && <span className="text-[11px] text-ink-faint">正常</span>}
                </DropdownMenuItem>
              ))}
            </DropdownMenuContent>
          </DropdownMenu>
        </div>
      </div>

      {/* Shadowing / loop modes */}
      <div className="mt-3.5 flex flex-wrap items-center gap-2">
        <button
          type="button"
          onClick={toggleShadowing}
          disabled={!hasCues}
          aria-pressed={shadowing}
          title="跟读模式：每句播完自动暂停，留出时间跟读（S）"
          className={cn('mode-chip', shadowing && 'is-on')}
        >
          <Mic className="size-3.5" />
          跟读模式
        </button>
        <button
          type="button"
          onClick={toggleLoopCue}
          disabled={!hasCues}
          aria-pressed={loopCue}
          title="单句循环（L）"
          className={cn('mode-chip', loopCue && 'is-on')}
        >
          <Repeat1 className="size-3.5" />
          单句循环
        </button>
        <button
          type="button"
          onClick={toggleAbLoop}
          disabled={!hasCues}
          aria-pressed={!!abLoop}
          title="A-B 循环（默认当前句，可播放中再设 A / B）"
          className={cn('mode-chip', abLoop && 'is-on')}
        >
          <Repeat className="size-3.5" />
          A-B 循环
        </button>
        <button
          type="button"
          onClick={toggleSelectionMode}
          disabled={!hasCues}
          aria-pressed={selectionMode}
          data-testid="selection-mode-toggle"
          title="选择模式：暂停并划选字幕文字，添加到笔记（Esc 退出）"
          className={cn('mode-chip', selectionMode && 'is-on')}
        >
          <MousePointer2 className="size-3.5" />
          选择模式
        </button>
        {selectionMode && (
          <span className="text-[11px] text-[#f7d3a6]">
            划选同一句内的文字添加到笔记 · 滚轮可滚动 · Esc 或点击播放退出
          </span>
        )}
        {(loopCue || abLoop) && (
          <div className="flex items-center gap-1">
            {REPEAT_OPTIONS.map((option) => {
              const value = parseRepeat(option.value)
              const active = loopRepeat === value
              return (
                <button
                  key={option.value}
                  type="button"
                  title={option.title}
                  onClick={() => usePlayerStore.getState().setLoopRepeat(value)}
                  className={cn(
                    'rounded-full px-2 py-1 font-mono text-[11px] transition',
                    active ? 'bg-[#f7bd78]/20 text-[#fbd7ab]' : 'text-white/45 hover:text-white/80',
                  )}
                >
                  {option.label}
                </button>
              )
            })}
          </div>
        )}
        {abLoop && (
          <div className="flex items-center gap-1 text-[11px] text-white/55">
            <button
              type="button"
              className="rounded-full border border-white/15 px-2 py-0.5 hover:border-[#f7bd78]/60 hover:text-[#fbd7ab]"
              onClick={() => setAbPoint('a')}
              title="把当前位置设为 A 点"
            >
              设 A
            </button>
            <button
              type="button"
              className="rounded-full border border-white/15 px-2 py-0.5 hover:border-[#f7bd78]/60 hover:text-[#fbd7ab]"
              onClick={() => setAbPoint('b')}
              title="把当前位置设为 B 点"
            >
              设 B
            </button>
          </div>
        )}
        {shadowing && !shadowWait && (
          <span className="font-mono text-[11px] text-[#f7d3a6]">
            第 {Math.min(shadowPlaysDone + 1, shadowPlays)}/{shadowPlays} 遍
          </span>
        )}
        {shadowing && shadowWait && <ShadowCountdown />}
      </div>

      {shadowing && (
        <div className="mt-2.5 flex flex-wrap items-center gap-x-4 gap-y-2 rounded-2xl border border-white/10 bg-white/[0.045] px-3 py-2 text-[11px] text-white/65">
          <div className="flex items-center gap-1.5">
            <span>停顿</span>
            <Segmented<ShadowWaitMode>
              tone="dark"
              value={shadowWaitMode}
              onChange={(mode) => usePlayerStore.getState().setShadowWaitMode(mode)}
              options={[
                { value: 'fixed', label: '固定秒数' },
                { value: 'ratio', label: '按句长比例' },
              ]}
            />
          </div>
          {shadowWaitMode === 'fixed' ? (
            <div className="flex items-center gap-1">
              <button
                type="button"
                className="flex size-5 items-center justify-center rounded-full border border-white/15 hover:border-white/40"
                onClick={() => usePlayerStore.getState().setShadowWaitSec(shadowWaitSec - 1)}
                aria-label="减少停顿秒数"
              >
                −
              </button>
              <span className="w-9 text-center font-mono text-white/85">{shadowWaitSec}s</span>
              <button
                type="button"
                className="flex size-5 items-center justify-center rounded-full border border-white/15 hover:border-white/40"
                onClick={() => usePlayerStore.getState().setShadowWaitSec(shadowWaitSec + 1)}
                aria-label="增加停顿秒数"
              >
                +
              </button>
            </div>
          ) : (
            <div className="flex items-center gap-1">
              {[0.6, 0.8, 1.0, 1.2].map((ratio) => (
                <button
                  key={ratio}
                  type="button"
                  onClick={() => usePlayerStore.getState().setShadowRatio(ratio)}
                  className={cn(
                    'rounded-full px-1.5 py-0.5 font-mono transition',
                    Math.abs(shadowRatio - ratio) < 0.05
                      ? 'bg-[#f7bd78]/20 text-[#fbd7ab]'
                      : 'text-white/45 hover:text-white/80',
                  )}
                  title="停顿时间 = 句长 × 比例"
                >
                  {ratio.toFixed(1)}×
                </button>
              ))}
            </div>
          )}
          <div className="flex items-center gap-1.5">
            <span>每句</span>
            <Segmented<number>
              tone="dark"
              value={shadowPlays}
              onChange={(plays) => usePlayerStore.getState().setShadowPlays(plays)}
              options={[
                { value: 1, label: '1 遍' },
                { value: 2, label: '2 遍' },
                { value: 3, label: '3 遍' },
              ]}
            />
          </div>
          <span className="hidden text-white/35 lg:inline">空格可跳过停顿 · 点击任意句可重新定位</span>
        </div>
      )}
    </div>
  )
}
