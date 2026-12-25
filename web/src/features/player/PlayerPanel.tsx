import { useEffect } from 'react'
import { AlertTriangle, AudioLines, Loader2, Mic } from 'lucide-react'
import { cn, formatTime } from '@/lib/utils'
import { player } from '@/lib/player'
import { LyricsView } from './LyricsView'
import { Controls } from './Controls'
import { usePlayerStore } from './playerStore'
import { BACKEND_LABELS, PHASE_LABELS, type Cue, type Episode } from '@/types'

function ProcessingPlaceholder({ episode }: { episode: Episode }) {
  const failed = episode.status === 'failed'
  const phaseLabel = failed
    ? PHASE_LABELS[episode.failed_phase || ''] || '处理失败'
    : episode.status === 'queued'
      ? '排队中'
      : PHASE_LABELS[episode.phase || 'extracting'] || '处理中'
  return (
    <div className="flex h-full flex-col items-center justify-center px-8 py-10 text-center">
      {failed ? (
        <>
          <div className="mb-5 flex size-16 items-center justify-center rounded-3xl bg-[#b23a3a]/20 text-[#ff9d8a]">
            <AlertTriangle className="size-7" />
          </div>
          <div className="font-serif text-xl text-white/90">这一步没有走通</div>
          <div className="mt-2 max-w-sm text-sm leading-relaxed text-white/50">
            {episode.error || '处理失败，请在右侧查看详情后重试。'}
          </div>
          <div className="mt-4 rounded-full border border-white/12 px-3 py-1 font-mono text-[11px] text-white/45">
            失败阶段：{phaseLabel}
          </div>
        </>
      ) : (
        <>
          <div className="mb-6 flex h-16 items-end gap-1.5 text-[#f7bd78]">
            {[0.1, 0.3, 0.55, 0.2, 0.7, 0.4, 0.85, 0.25, 0.6, 0.15, 0.45, 0.3].map((delay, index) => (
              <span
                key={index}
                className="w-1.5 origin-bottom rounded-full bg-current"
                style={{
                  height: `${22 + ((index * 17) % 34)}px`,
                  animation: `eq 1.05s ease-in-out ${delay}s infinite`,
                }}
              />
            ))}
          </div>
          <div className="flex items-center gap-2 font-serif text-xl text-white/90">
            <Loader2 className="size-4 animate-spin text-[#f7bd78]" />
            {episode.status === 'queued' ? '正在排队，马上开始' : `${phaseLabel}中…`}
          </div>
          <div className="mt-2 text-sm text-white/45">
            {episode.phase === 'transcribing'
              ? '本机语音模型正在识别词句与时间戳，可以先离开页面，处理会在后台继续。'
              : episode.phase === 'extracting'
                ? '正在提取播放音轨与转写音频…'
                : '音频就绪后这里会出现滚动字幕与跟读控制。'}
          </div>
          <div className="mt-6 h-1 w-56 overflow-hidden rounded-full bg-white/10">
            <div
              className="h-full rounded-full bg-gradient-to-r from-[#f0a868] to-[#f9c78a] transition-all duration-500"
              style={{ width: `${Math.max(4, Math.round((episode.progress || 0) * 100))}%` }}
            />
          </div>
          <div className="mt-2 font-mono text-[11px] text-white/40">{Math.round((episode.progress || 0) * 100)}%</div>
        </>
      )}
    </div>
  )
}

function NoTranscript() {
  return (
    <div className="flex h-full flex-col items-center justify-center px-8 text-center">
      <div className="mb-4 flex size-16 items-center justify-center rounded-3xl bg-white/[0.06] text-white/50">
        <Mic className="size-7" />
      </div>
      <div className="font-serif text-xl text-white/85">这期还没有字幕</div>
      <div className="mt-2 text-sm text-white/45">转写完成后会自动出现逐句字幕。</div>
    </div>
  )
}

interface PlayerPanelProps {
  episode: Episode
  cues: Cue[]
  transcriptLoading: boolean
  favoriteCue: boolean
  onToggleFavoriteCue: () => void
  favoriteBusy?: boolean
  className?: string
}

export function PlayerPanel({
  episode,
  cues,
  transcriptLoading,
  favoriteCue,
  onToggleFavoriteCue,
  favoriteBusy,
  className,
}: PlayerPanelProps) {
  // Load the audio element whenever the playable track appears or changes.
  useEffect(() => {
    player.load(episode.has_audio ? episode.audio_url : null)
  }, [episode.has_audio, episode.audio_url])

  const backendLabel = BACKEND_LABELS[episode.backend || ''] || episode.backend || '未转写'
  const hasPlayer = episode.has_audio || cues.length > 0

  return (
    <section
      className={cn(
        'stage-panel flex h-[calc(100dvh-136px)] min-h-[580px] flex-col rounded-[28px] lg:h-full lg:min-h-0',
        className,
      )}
    >
      {/* Stage header */}
      <div className="relative z-10 flex items-center gap-3 px-5 pb-1 pt-5 sm:px-6">
        <div className="flex size-10 shrink-0 items-center justify-center overflow-hidden rounded-xl bg-white/[0.08] text-[#f7bd78] ring-1 ring-white/10">
          {episode.cover_url ? (
            <img src={episode.cover_url} alt="" className="size-full object-cover" />
          ) : (
            <AudioLines className="size-5" />
          )}
        </div>
        <div className="min-w-0 flex-1">
          <div className="truncate text-[13px] font-medium text-white/85">{episode.title}</div>
          <div className="mt-0.5 flex items-center gap-2 font-mono text-[10.5px] uppercase tracking-[0.12em] text-white/40">
            <span className="truncate">{backendLabel}</span>
            <span>·</span>
            <span className="shrink-0">{cues.length ? `${cues.length} 句` : formatTime(episode.duration_ms)}</span>
            {episode.status === 'processing' && (
              <>
                <span>·</span>
                <span className="shrink-0 text-[#f7bd78]">
                  {PHASE_LABELS[episode.phase || ''] || '处理中'} {Math.round((episode.progress || 0) * 100)}%
                </span>
              </>
            )}
          </div>
        </div>
      </div>

      {/* Lyrics or placeholder */}
      <div className="relative z-10 min-h-0 flex-1">
        {cues.length > 0 ? (
          <LyricsView />
        ) : transcriptLoading ? (
          <div className="flex h-full flex-col items-center justify-center gap-3 text-white/50">
            <Loader2 className="size-5 animate-spin text-[#f7bd78]" />
            <span className="text-sm">正在载入字幕…</span>
          </div>
        ) : episode.status === 'queued' || episode.status === 'processing' || episode.status === 'failed' ? (
          <ProcessingPlaceholder episode={episode} />
        ) : (
          <NoTranscript />
        )}
      </div>

      {/* Transport + shadowing modes */}
      {hasPlayer ? (
        <Controls favoriteCue={favoriteCue} onToggleFavoriteCue={onToggleFavoriteCue} favoriteDisabled={favoriteBusy} />
      ) : (
        <div className="relative z-10 px-6 pb-6 text-center text-xs text-white/35">
          音频提取完成后即可播放，转写完成后出现滚动字幕
        </div>
      )}
    </section>
  )
}
