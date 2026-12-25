import { AlertTriangle, Check, Circle, Loader2, RotateCw } from 'lucide-react'
import { cn } from '@/lib/utils'
import { BACKEND_LABELS, PHASE_LABELS, type Episode } from '@/types'
import { Button } from '@/components/ui/button'

type StepState = 'done' | 'current' | 'pending' | 'failed'

interface Step {
  key: string
  label: string
  state: StepState
}

function buildSteps(episode: Episode): Step[] {
  const phaseOrder = ['extracting', 'transcribing', 'aligning', 'generating_notes', 'done']
  const pIndex = episode.phase ? phaseOrder.indexOf(episode.phase) : -1
  const working = episode.status === 'processing' || episode.status === 'queued'
  const transcribed = episode.has_transcript || pIndex > 2 || episode.status === 'ready' || episode.status === 'partial'
  const failed = episode.failed_phase

  const state = (key: string, isDone: boolean): StepState => {
    if (isDone) return 'done'
    if (episode.status === 'failed' && failed === key) return 'failed'
    if (working && episode.phase === key) return 'current'
    return 'pending'
  }

  const extractingDone = (episode.has_audio && pIndex !== 0) || pIndex > 0 || transcribed
  const extractState: StepState =
    episode.status === 'failed' && (failed === 'extracting' || (!failed && !episode.has_audio))
      ? 'failed'
      : state('extracting', extractingDone)
  const backend = BACKEND_LABELS[episode.backend || ''] || episode.backend || ''
  const notesDone = episode.status === 'ready'
  return [
    { key: 'extracting', label: '音频提取', state: extractState },
    { key: 'transcribing', label: backend ? `转写（${backend}）` : '转写', state: state('transcribing', transcribed) },
    { key: 'aligning', label: '对齐与切句', state: state('aligning', transcribed) },
    {
      key: 'generating_notes',
      label: `生成笔记（${episode.notes_ready}/${episode.notes_total}）`,
      state: state('generating_notes', notesDone),
    },
  ]
}

function StepIcon({ state }: { state: StepState }) {
  if (state === 'done') {
    return (
      <span className="flex size-6 items-center justify-center rounded-full bg-moss/12 text-moss">
        <Check className="size-3.5" strokeWidth={2.5} />
      </span>
    )
  }
  if (state === 'current') {
    return (
      <span className="flex size-6 items-center justify-center rounded-full bg-accent-soft text-accent">
        <Loader2 className="size-3.5 animate-spin" />
      </span>
    )
  }
  if (state === 'failed') {
    return (
      <span className="flex size-6 items-center justify-center rounded-full bg-danger/12 text-danger">
        <AlertTriangle className="size-3.5" />
      </span>
    )
  }
  return (
    <span className="flex size-6 items-center justify-center rounded-full text-ink-faint">
      <Circle className="size-3.5" />
    </span>
  )
}

interface ProcessingCardProps {
  episode: Episode
  onRetry: () => void
  retrying?: boolean
  compact?: boolean
}

export function ProcessingCard({ episode, onRetry, retrying, compact }: ProcessingCardProps) {
  const steps = buildSteps(episode)
  const failed = episode.status === 'failed'
  const pct = Math.round((episode.progress || 0) * 100)

  if (failed) {
    return (
      <div className="rounded-3xl border border-danger/25 bg-danger/[0.05] p-5">
        <div className="flex items-start gap-3">
          <div className="mt-0.5 flex size-9 shrink-0 items-center justify-center rounded-2xl bg-danger/12 text-danger">
            <AlertTriangle className="size-4.5" />
          </div>
          <div className="min-w-0 flex-1">
            <div className="font-serif text-lg font-semibold text-ink">处理失败</div>
            <div className="mt-0.5 text-xs text-ink-soft">
              失败阶段：{PHASE_LABELS[episode.failed_phase || ''] || episode.failed_phase || '未知'}
            </div>
            <div className="mt-2 rounded-2xl bg-card/70 px-3 py-2 text-[13px] leading-relaxed text-danger break-words">
              {episode.error || '未知错误'}
            </div>
            <div className="mt-3 flex items-center gap-3">
              <Button size="sm" onClick={onRetry} disabled={retrying}>
                <RotateCw className={cn('size-3.5', retrying && 'animate-spin')} />
                从失败阶段重试
              </Button>
              <span className="text-xs text-ink-faint">已完成的阶段会自动跳过</span>
            </div>
          </div>
        </div>
      </div>
    )
  }

  if (!compact && episode.status !== 'processing' && episode.status !== 'queued') return null

  return (
    <div className="rounded-3xl border border-line bg-card/75 p-5 shadow-paper">
      <div className="flex items-center justify-between gap-3">
        <div>
          <div className="flex items-center gap-2 font-serif text-lg font-semibold text-ink">
            {episode.status === 'queued' ? '排队等待处理' : `正在处理 · ${PHASE_LABELS[episode.phase || ''] || '准备中'}`}
            {(episode.status === 'processing' || episode.status === 'queued') && (
              <Loader2 className="size-4 animate-spin text-accent" />
            )}
          </div>
          <div className="mt-0.5 text-xs text-ink-soft">
            可以离开页面，后台会继续处理；回来后进度会自动恢复。
          </div>
        </div>
        <div className="font-mono text-sm tabular-nums text-ink-soft">{pct}%</div>
      </div>

      <div className="mt-3 h-1.5 overflow-hidden rounded-full bg-ink/[0.07]">
        <div
          className="h-full rounded-full bg-gradient-to-r from-accent to-gold transition-all duration-500"
          style={{ width: `${Math.max(3, pct)}%` }}
        />
      </div>

      <ul className="mt-4 space-y-2.5">
        {steps.map((step) => (
          <li key={step.key} className="flex items-center gap-2.5 text-sm">
            <StepIcon state={step.state} />
            <span
              className={cn(
                step.state === 'done' && 'text-ink-soft',
                step.state === 'current' && 'font-medium text-ink',
                step.state === 'pending' && 'text-ink-faint',
                step.state === 'failed' && 'text-danger',
              )}
            >
              {step.label}
            </span>
            {step.state === 'current' && episode.phase === 'transcribing' && (
              <span className="ml-auto font-mono text-[11px] text-ink-faint">{pct}%</span>
            )}
          </li>
        ))}
      </ul>
      {episode.status === 'processing' && episode.phase === 'generating_notes' && (
        <p className="mt-4 text-xs leading-relaxed text-ink-faint">
          笔记模块会逐个生成并出现在下方；单个模块失败不影响其他模块与播放。
        </p>
      )}
    </div>
  )
}
