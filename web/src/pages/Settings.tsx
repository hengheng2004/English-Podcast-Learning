import { useEffect, useState, type ReactNode } from 'react'
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import { toast } from 'sonner'
import {
  BadgeCheck,
  Check,
  Copy,
  Database,
  HardDrive,
  KeyRound,
  Loader2,
  Pencil,
  Plus,
  RefreshCw,
  ShieldCheck,
  Sparkles,
  Trash2,
  Zap,
} from 'lucide-react'
import {
  getSettings,
  getSystemModels,
  getSystemStorage,
  putSettings,
  testLLM,
} from '@/lib/api'
import { cn, formatBytes } from '@/lib/utils'
import {
  MODULE_KEYS,
  MODULE_TITLES,
  MODULE_TITLES_EN,
  type CueOptions,
  type LLMProfile,
  type NoteModuleKey,
  type Settings,
} from '@/types'
import { Button } from '@/components/ui/button'
import { Badge } from '@/components/ui/badge'
import { Switch } from '@/components/ui/switch'
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog'
import { ProfileDialog } from '@/features/settings/ProfileDialog'
import { NumberField } from '@/components/ui/number-field'

function editablePart(s: Settings) {
  return {
    transcription: s.transcription,
    note_prefs: s.note_prefs,
    upload: s.upload,
    storage: s.storage,
  }
}

function SectionCard({
  id,
  icon,
  title,
  description,
  children,
  aside,
}: {
  id?: string
  icon: ReactNode
  title: string
  description?: string
  children: ReactNode
  aside?: ReactNode
}) {
  return (
    <section id={id} className="paper-card scroll-mt-24 p-5 sm:p-6">
      <div className="mb-4 flex items-start justify-between gap-3">
        <div className="flex items-start gap-3">
          <div className="mt-0.5 flex size-9 shrink-0 items-center justify-center rounded-2xl bg-accent-soft text-accent">
            {icon}
          </div>
          <div>
            <h2 className="font-serif text-[21px] font-semibold tracking-tight text-ink">{title}</h2>
            {description && <p className="mt-1 max-w-2xl text-[13px] leading-relaxed text-ink-soft">{description}</p>}
          </div>
        </div>
        {aside}
      </div>
      {children}
    </section>
  )
}

function CopyCommand({ command }: { command: string }) {
  const [copied, setCopied] = useState(false)
  return (
    <div className="flex items-center gap-2 rounded-xl border border-line bg-paper/70 px-3 py-2">
      <code className="min-w-0 flex-1 overflow-x-auto whitespace-nowrap font-mono text-[11.5px] text-ink-soft">
        {command}
      </code>
      <button
        type="button"
        onClick={() => {
          navigator.clipboard?.writeText(command).then(
            () => {
              setCopied(true)
              window.setTimeout(() => setCopied(false), 1500)
            },
            () => toast.error('复制失败，请手动选择命令'),
          )
        }}
        className="shrink-0 rounded-full p-1.5 text-ink-faint transition hover:bg-ink/[0.06] hover:text-ink"
        title="复制命令"
        aria-label="复制命令"
      >
        {copied ? <Check className="size-3.5 text-moss" /> : <Copy className="size-3.5" />}
      </button>
    </div>
  )
}

const LIMIT_FIELDS: Array<{ module: NoteModuleKey; key: keyof Settings['note_prefs'] }> = [
  { module: 'vocabulary', key: 'max_vocabulary' },
  { module: 'phrases', key: 'max_phrases' },
  { module: 'expressions', key: 'max_expressions' },
  { module: 'hard_sentences', key: 'max_hard_sentences' },
  { module: 'culture', key: 'max_culture' },
  { module: 'practice', key: 'max_practice' },
]

const BACKEND_BADGES: Record<string, { label: string; variant: 'accent' | 'amber' | 'outline' }> = {
  'qwen3-0.6b': { label: '推荐 · 轻量', variant: 'accent' },
  'qwen3-1.7b': { label: '高精度 · 内存占用大', variant: 'amber' },
  'apple-en': { label: '仅纯英文', variant: 'outline' },
}

export default function SettingsPage() {
  const queryClient = useQueryClient()
  const settingsQuery = useQuery({ queryKey: ['settings'], queryFn: getSettings })
  const modelsQuery = useQuery({ queryKey: ['system-models'], queryFn: getSystemModels, staleTime: 15_000 })
  const storageQuery = useQuery({ queryKey: ['system-storage'], queryFn: getSystemStorage, staleTime: 15_000 })
  const settings = settingsQuery.data

  const [draft, setDraft] = useState<Settings | null>(null)
  const [profileDialogOpen, setProfileDialogOpen] = useState(false)
  const [editingProfile, setEditingProfile] = useState<LLMProfile | null>(null)
  const [deleteTarget, setDeleteTarget] = useState<LLMProfile | null>(null)
  const [testingProfileId, setTestingProfileId] = useState<string | null>(null)
  const [testResults, setTestResults] = useState<Record<string, { ok: boolean; text: string }>>({})

  useEffect(() => {
    if (settings && !draft) setDraft(structuredClone(settings))
  }, [settings, draft])

  const dirty = !!draft && !!settings && JSON.stringify(editablePart(draft)) !== JSON.stringify(editablePart(settings))

  const patchDraft = (updater: (current: Settings) => Settings) => {
    setDraft((prev) => (prev ? updater(prev) : prev))
  }

  const saveMutation = useMutation({
    mutationFn: (next: Settings) => putSettings(editablePart(next)),
    onSuccess: (updated) => {
      queryClient.setQueryData(['settings'], updated)
      setDraft((prev) =>
        prev
          ? {
              ...structuredClone(updated),
              llm_profiles: prev.llm_profiles,
              active_profile_id: prev.active_profile_id,
            }
          : structuredClone(updated),
      )
      toast.success('设置已保存')
    },
    onError: (error: Error) => toast.error(error.message),
  })

  const profilesMutation = useMutation({
    mutationFn: (payload: { llm_profiles: LLMProfile[]; active_profile_id: string | null }) =>
      putSettings(payload),
    onSuccess: (updated) => {
      queryClient.setQueryData(['settings'], updated)
      setDraft((prev) =>
        prev
          ? {
              ...prev,
              llm_profiles: updated.llm_profiles,
              active_profile_id: updated.active_profile_id,
            }
          : prev,
      )
    },
    onError: (error: Error) => toast.error(error.message),
  })

  const commitProfiles = (profiles: LLMProfile[], activeId: string | null, message?: string, onDone?: () => void) => {
    profilesMutation.mutate(
      { llm_profiles: profiles, active_profile_id: activeId },
      {
        onSuccess: () => {
          if (message) toast.success(message)
          onDone?.()
        },
      },
    )
  }

  if (settingsQuery.isLoading || !draft || !settings) {
    return (
      <div className="mx-auto max-w-4xl px-4 py-10 sm:px-6">
        <div className="shimmer h-9 w-40 rounded-full" />
        <div className="mt-6 space-y-4">
          {[0, 1, 2].map((n) => (
            <div key={n} className="shimmer h-40 rounded-3xl" />
          ))}
        </div>
      </div>
    )
  }

  const profiles = draft.llm_profiles
  const activeId = draft.active_profile_id
  const models = modelsQuery.data?.models ?? []
  const backends = modelsQuery.data?.backends ?? []
  const backendMap = Object.fromEntries(backends.map((b) => [b.id, b]))
  const storage = storageQuery.data

  const handleSaveProfile = (profile: LLMProfile) => {
    if (editingProfile) {
      const next = profiles.map((p) => (p.id === editingProfile.id ? profile : p))
      commitProfiles(next, activeId, 'Profile 已更新', () => {
        setProfileDialogOpen(false)
        setEditingProfile(null)
      })
    } else {
      const next = [...profiles, profile]
      commitProfiles(next, activeId, 'Profile 已添加', () => {
        setProfileDialogOpen(false)
        setEditingProfile(null)
      })
    }
  }

  const handleTestSaved = async (profile: LLMProfile) => {
    setTestingProfileId(profile.id)
    try {
      const result = await testLLM({ ...profile, api_key: profile.api_key })
      setTestResults((prev) => ({
        ...prev,
        [profile.id]: {
          ok: result.ok,
          text: result.ok ? `${result.message}${result.latency_ms !== null ? ` · ${result.latency_ms} ms` : ''}` : result.message,
        },
      }))
    } catch (error) {
      setTestResults((prev) => ({ ...prev, [profile.id]: { ok: false, text: (error as Error).message } }))
    } finally {
      setTestingProfileId(null)
    }
  }

  const setBackend = (id: string) => {
    const info = backendMap[id]
    if (info && !info.ready) {
      toast.error(info.reason || '该转写后端尚未就绪')
      return
    }
    patchDraft((d) => ({ ...d, transcription: { ...d.transcription, backend: id } }))
  }

  return (
    <div className="mx-auto max-w-4xl px-4 pb-28 pt-8 sm:px-6">
      <div className="mb-6 flex flex-wrap items-end justify-between gap-3">
        <div>
          <h1 className="font-serif text-[30px] font-semibold tracking-tight text-ink">设置</h1>
          <p className="mt-1 text-sm text-ink-soft">本地单用户配置：所有密钥与数据只保存在这台电脑的 data/ 目录。</p>
        </div>
        <div className="flex items-center gap-2">
          <Button variant="outline" size="sm" onClick={() => queryClient.invalidateQueries({ queryKey: ['system-models'] })}>
            <RefreshCw className="size-3.5" />
            刷新模型状态
          </Button>
        </div>
      </div>

      <div className="space-y-5">
        {/* ------------------------------ LLM Profiles ------------------------------ */}
        <SectionCard
          icon={<Sparkles className="size-4.5" />}
          title="LLM 笔记模型"
          description="只实现 OpenAI 兼容的 /chat/completions，可维护多个 Profile 并随时切换，无需重启。切换后 Worker 的下一批笔记任务立即生效。"
          aside={
            <Button
              size="sm"
              onClick={() => {
                setEditingProfile(null)
                setProfileDialogOpen(true)
              }}
            >
              <Plus className="size-4" />
              新增 Profile
            </Button>
          }
        >
          {profiles.length === 0 ? (
            <div className="rounded-2xl border border-dashed border-line-strong/80 bg-paper/40 px-5 py-8 text-center">
              <div className="mx-auto flex size-11 items-center justify-center rounded-2xl bg-ink/[0.05] text-ink-faint">
                <KeyRound className="size-5" />
              </div>
              <div className="mt-3 font-serif text-lg font-semibold text-ink">还没有 LLM Profile</div>
              <div className="mx-auto mt-1.5 max-w-md text-sm leading-relaxed text-ink-soft">
                转写、字幕、跟读播放器不需要 LLM 就能用。要生成 7 个学习笔记模块，请添加一个 OpenAI 兼容配置（DeepSeek、通义千问、OpenRouter、OpenAI、本地 Ollama 均可），并填入自己的 API Key。
              </div>
              <Button
                className="mt-4"
                onClick={() => {
                  setEditingProfile(null)
                  setProfileDialogOpen(true)
                }}
              >
                <Plus className="size-4" />
                添加第一个 Profile
              </Button>
            </div>
          ) : (
            <div className="space-y-3">
              {profiles.map((profile) => {
                const active = profile.id === activeId
                const testing = testingProfileId === profile.id
                const result = testResults[profile.id]
                return (
                  <div
                    key={profile.id}
                    className={cn(
                      'rounded-2xl border p-4 transition-colors',
                      active ? 'border-accent/60 bg-accent-soft/30' : 'border-line bg-card/60',
                    )}
                  >
                    <div className="flex flex-wrap items-start justify-between gap-3">
                      <div className="min-w-0 flex-1">
                        <div className="flex flex-wrap items-center gap-2">
                          <span className="font-serif text-[18px] font-semibold text-ink">{profile.name}</span>
                          {active && (
                            <Badge variant="accent">
                              <BadgeCheck className="size-3" />
                              当前启用
                            </Badge>
                          )}
                          <Badge variant="outline" className="bg-paper/60 font-mono font-normal normal-case">
                            {profile.model}
                          </Badge>
                        </div>
                        <div className="mt-1 break-all font-mono text-[11.5px] text-ink-faint">{profile.base_url}</div>
                        <div className="mt-1.5 flex flex-wrap items-center gap-x-3 gap-y-1 text-[11px] text-ink-faint">
                          <span className="inline-flex items-center gap-1">
                            <KeyRound className="size-3" />
                            {profile.has_api_key ? `Key ${profile.api_key}` : '未设置 API Key（本地模型可留空）'}
                          </span>
                          <span className="font-mono">温度 {profile.temperature}</span>
                          <span className="font-mono">JSON: {profile.json_mode}</span>
                          <span className="font-mono">超时 {profile.timeout_s}s</span>
                          <span className="font-mono">上限 {profile.max_output_tokens}</span>
                        </div>
                      </div>
                      <div className="flex shrink-0 flex-wrap items-center gap-1.5">
                        {!active && (
                          <Button
                            size="xs"
                            variant="ink"
                            disabled={profilesMutation.isPending}
                            onClick={() => commitProfiles(profiles, profile.id, `已切换到 ${profile.name}`)}
                          >
                            设为当前
                          </Button>
                        )}
                        <Button size="xs" variant="outline" onClick={() => handleTestSaved(profile)} disabled={testing}>
                          {testing ? <Loader2 className="size-3 animate-spin" /> : <Zap className="size-3" />}
                          {testing ? '测试中' : '测试连接'}
                        </Button>
                        <Button
                          size="icon-sm"
                          variant="ghost"
                          title="编辑"
                          aria-label="编辑 Profile"
                          onClick={() => {
                            setEditingProfile(profile)
                            setProfileDialogOpen(true)
                          }}
                        >
                          <Pencil className="size-3.5" />
                        </Button>
                        <Button
                          size="icon-sm"
                          variant="danger-ghost"
                          title="删除"
                          aria-label="删除 Profile"
                          onClick={() => setDeleteTarget(profile)}
                        >
                          <Trash2 className="size-3.5" />
                        </Button>
                      </div>
                    </div>
                    {result && (
                      <div
                        className={cn(
                          'mt-3 break-words rounded-xl px-3 py-2 text-xs leading-relaxed',
                          result.ok ? 'bg-moss/[0.08] text-moss' : 'bg-danger/[0.08] text-danger',
                        )}
                      >
                        {result.text}
                      </div>
                    )}
                  </div>
                )
              })}
            </div>
          )}
          <div className="mt-4 flex items-start gap-2 rounded-xl bg-paper/60 px-3 py-2.5 text-[11.5px] leading-relaxed text-ink-faint">
            <ShieldCheck className="mt-0.5 size-3.5 shrink-0" />
            API Key 只保存在本机 SQLite（data/app.sqlite3），接口返回时自动脱敏；转写文本会发送给你配置的 LLM 服务商，音频与视频不会离开本机。
          </div>
        </SectionCard>

        {/* ------------------------------ Transcription ------------------------------ */}
        <SectionCard
          icon={<Zap className="size-4.5" />}
          title="转写与字幕"
          description="语音识别在本机运行，产出带词级时间戳的字幕与跟读句。默认使用轻量的 Qwen3-ASR-0.6B；16 GB 内存的机器不建议日常使用 1.7B。"
        >
          <div className="grid gap-3">
            {backends.map((backend) => {
              const selected = draft.transcription.backend === backend.id
              const badge = BACKEND_BADGES[backend.id]
              return (
                <button
                  key={backend.id}
                  type="button"
                  onClick={() => setBackend(backend.id)}
                  aria-pressed={selected}
                  className={cn(
                    'flex w-full items-start gap-3 rounded-2xl border p-4 text-left transition-all',
                    selected
                      ? 'border-accent bg-accent-soft/40 shadow-paper'
                      : 'border-line bg-card/55 hover:border-line-strong hover:bg-card',
                    !backend.ready && 'opacity-75',
                  )}
                >
                  <span
                    className={cn(
                      'mt-0.5 flex size-[18px] shrink-0 items-center justify-center rounded-full border-2',
                      selected ? 'border-accent' : 'border-line-strong',
                    )}
                  >
                    {selected && <span className="size-2.5 rounded-full bg-accent" />}
                  </span>
                  <span className="min-w-0 flex-1">
                    <span className="flex flex-wrap items-center gap-2">
                      <span className="text-sm font-medium text-ink">{backend.label}</span>
                      {badge && <Badge variant={badge.variant}>{badge.label}</Badge>}
                      {backend.ready ? (
                        <Badge variant="moss">已就绪</Badge>
                      ) : (
                        <Badge variant="danger">未就绪</Badge>
                      )}
                    </span>
                    <span className="mt-1 block text-xs leading-relaxed text-ink-soft">{backend.description}</span>
                    {!backend.ready && backend.reason && (
                      <span className="mt-1 block text-[11px] text-danger">{backend.reason}</span>
                    )}
                  </span>
                </button>
              )
            })}
          </div>

          <div className="mt-4 grid gap-3 sm:grid-cols-2">
            <label className="block">
              <span className="mb-1.5 block text-xs font-medium text-ink-soft">语言提示</span>
              <select
                className="field-input"
                value={draft.transcription.locale}
                onChange={(e) =>
                  patchDraft((d) => ({
                    ...d,
                    transcription: { ...d.transcription, locale: e.target.value },
                  }))
                }
              >
                <option value="auto">自动检测（推荐，支持中英混说）</option>
                <option value="en-US">英语 English</option>
                <option value="zh-CN">中文（普通话）</option>
              </select>
            </label>
            <div className="rounded-2xl border border-line bg-paper/50 px-3.5 py-2.5 text-[11.5px] leading-relaxed text-ink-faint">
              模型权重全部位于项目内 <code className="font-mono text-ink-soft">models/hf-cache</code>，离线可用；单 Worker 单并发，其余任务自动排队。
            </div>
          </div>

          <details className="mt-4 rounded-2xl border border-line bg-paper/45 px-4 py-3">
            <summary className="cursor-pointer select-none text-sm font-medium text-ink-soft">
              高级：切句参数（跟读句长度与停顿）
            </summary>
            <div className="mt-3 max-w-md">
              <label className="block">
                <span className="mb-1 block text-[11.5px] font-medium text-ink-soft">切句方案</span>
                <select
                  className="field-input"
                  value={draft.transcription.cue.version}
                  onChange={(e) =>
                    patchDraft((d) => ({
                      ...d,
                      transcription: {
                        ...d.transcription,
                        cue: { ...d.transcription.cue, version: e.target.value as CueOptions['version'] },
                      },
                    }))
                  }
                >
                  <option value="sentence-v2">sentence-v2 · 整句一行，超长句才拆半句（推荐）</option>
                  <option value="classic-v1">classic-v1 · 旧版固定长度切句</option>
                </select>
              </label>
            </div>
            {draft.transcription.cue.version === 'sentence-v2' ? (
              <>
                <div className="mt-3 grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
                  {(
                    [
                      { key: 'max_sentence_units', label: '整句上限（权重）', hint: '默认 30；超过才拆半句', min: 8, max: 80, step: 1, integer: false },
                      { key: 'max_sentence_duration_ms', label: '整句最长毫秒', hint: '默认 12000；超过才拆', min: 3000, max: 60000, step: 500, integer: true },
                      { key: 'min_piece_units', label: '半句最小权重', hint: '默认 5；避免拆出碎片', min: 2, max: 15, step: 0.5, integer: false },
                      { key: 'sentence_pause_ms', label: '句间停顿 ms', hint: '默认 1200；无标点时断句', min: 400, max: 3000, step: 50, integer: true },
                      { key: 'clause_pause_ms', label: '从句停顿 ms', hint: '默认 300；可作拆点', min: 100, max: 1500, step: 50, integer: true },
                    ] as const
                  ).map((field) => (
                    <label key={field.key} className="block">
                      <span className="mb-1 block text-[11.5px] font-medium text-ink-soft">{field.label}</span>
                      <NumberField
                        min={field.min}
                        max={field.max}
                        step={field.step}
                        integer={field.integer}
                        value={draft.transcription.cue[field.key]}
                        onCommit={(value) =>
                          patchDraft((d) => ({
                            ...d,
                            transcription: {
                              ...d.transcription,
                              cue: { ...d.transcription.cue, [field.key]: value },
                            },
                          }))
                        }
                      />
                      <span className="mt-1 block text-[10.5px] text-ink-faint">
                        {field.hint}（{field.min}–{field.max}）
                      </span>
                    </label>
                  ))}
                </div>
                <p className="mt-2 text-[11px] leading-relaxed text-ink-faint">
                  sentence-v2：默认一句一行；只有超过上限的整句才拆半句，优先在逗号/分号/破折号、并列或从属连词前、从句停顿处拆分，并保证半句不少于最小权重。英文词 = 1，汉字 = 0.5，标点不计。
                </p>
              </>
            ) : (
              <div className="mt-3 grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
                {(
                  [
                    { key: 'max_units', label: '每句最大权重', hint: '英文词=1，汉字=0.5', min: 4, max: 60, step: 1 },
                    { key: 'max_duration_ms', label: '每句最长毫秒', hint: '默认 9000', min: 2000, max: 60000, step: 500 },
                    { key: 'pause_ms', label: '停顿切句阈值 ms', hint: '默认 600', min: 100, max: 5000, step: 50 },
                    { key: 'clause_break_min_units', label: '从句断句门槛', hint: '默认 8', min: 1, max: 60, step: 1 },
                  ] as const
                ).map((field) => (
                  <label key={field.key} className="block">
                    <span className="mb-1 block text-[11.5px] font-medium text-ink-soft">{field.label}</span>
                    <NumberField
                      min={field.min}
                      max={field.max}
                      step={field.step}
                      value={draft.transcription.cue[field.key]}
                      onCommit={(value) =>
                        patchDraft((d) => ({
                          ...d,
                          transcription: {
                            ...d.transcription,
                            cue: { ...d.transcription.cue, [field.key]: value },
                          },
                        }))
                      }
                    />
                    <span className="mt-1 block text-[10.5px] text-ink-faint">
                      {field.hint}（{field.min}–{field.max}）
                    </span>
                  </label>
                ))}
              </div>
            )}
            <p className="mt-2 text-[11px] leading-relaxed text-ink-faint">
              修改后只影响之后新处理的剧集；已有剧集可在详情页点「重新切句」按当前方案重新切分（不重新转写，笔记锚点自动重映射）。
            </p>
          </details>

          <div className="mt-5">
            <div className="mb-2 flex items-center justify-between">
              <h3 className="text-xs font-medium uppercase tracking-[0.14em] text-ink-faint">本地模型文件</h3>
              {modelsQuery.isFetching && <Loader2 className="size-3.5 animate-spin text-ink-faint" />}
            </div>
            <div className="grid gap-2">
              {models.map((model) => (
                <div
                  key={model.key}
                  className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-line bg-card/60 px-3.5 py-2.5"
                >
                  <div className="min-w-0">
                    <div className="flex items-center gap-2 text-[13px] font-medium text-ink">
                      <span className="truncate">{model.repo}</span>
                      {model.downloaded ? (
                        <Badge variant="moss">已下载</Badge>
                      ) : (
                        <Badge variant="danger">未完整下载</Badge>
                      )}
                    </div>
                    <div className="mt-0.5 text-[11px] text-ink-faint">
                      {model.role}
                      {model.downloaded ? ` · ${formatBytes(model.size_bytes)}` : ''}
                    </div>
                  </div>
                  {!model.downloaded && (
                    <CopyCommand
                      command={`uv run python scripts/setup_models.py --size ${model.setup_size || '0.6b'}`}
                    />
                  )}
                </div>
              ))}
            </div>
            {modelsQuery.data && (
              <div className="mt-2 space-y-1.5">
                <CopyCommand command={modelsQuery.data.setup_commands.recommended || modelsQuery.data.setup_commands['0.6b']} />
                {(modelsQuery.data.backends.find((b) => b.id === 'apple-en')?.ready ?? true) ? null : (
                  <div className="text-[11px] leading-relaxed text-ink-faint">
                    如需 Apple Speech 纯英文快速模式，另需在项目根目录运行 <code className="font-mono">./scripts/build-native.sh</code>（需要 Xcode 命令行工具，仅 macOS 26+）。
                  </div>
                )}
              </div>
            )}
          </div>
        </SectionCard>

        {/* ------------------------------ Note preferences ------------------------------ */}
        <SectionCard
          icon={<Database className="size-4.5" />}
          title="笔记偏好"
          description="控制上传后要生成哪些笔记模块、每模块最多保留多少条。数量是上限而不是指标，宁缺毋滥。"
        >
          <div className="flex items-start justify-between gap-4 rounded-2xl border border-line bg-paper/45 px-4 py-3.5">
            <div>
              <div className="text-sm font-medium text-ink">自动生成笔记</div>
              <div className="mt-0.5 text-xs leading-relaxed text-ink-soft">
                开启：转写完成后自动生成所有已开启的模块。关闭：只完成字幕，7 个模块需要在详情页逐个点击生成（适合想省 API 费用时）。
              </div>
            </div>
            <Switch
              checked={draft.note_prefs.auto_generate_all}
              onCheckedChange={(checked) =>
                patchDraft((d) => ({ ...d, note_prefs: { ...d.note_prefs, auto_generate_all: checked } }))
              }
              aria-label="自动生成笔记"
            />
          </div>

          <div className="mt-4 grid gap-2 sm:grid-cols-2">
            {MODULE_KEYS.map((module) => (
              <div
                key={module}
                className="flex items-center justify-between gap-3 rounded-xl border border-line bg-card/55 px-3.5 py-2.5"
              >
                <div className="min-w-0">
                  <div className="text-[13px] font-medium text-ink">{MODULE_TITLES[module]}</div>
                  <div className="font-mono text-[10px] uppercase tracking-wider text-ink-faint">
                    {module} · {MODULE_TITLES_EN[module]}
                  </div>
                </div>
                <Switch
                  checked={draft.note_prefs.enabled_modules[module]}
                  onCheckedChange={(checked) =>
                    patchDraft((d) => ({
                      ...d,
                      note_prefs: {
                        ...d.note_prefs,
                        enabled_modules: { ...d.note_prefs.enabled_modules, [module]: checked },
                      },
                    }))
                  }
                  aria-label={`启用 ${MODULE_TITLES[module]}`}
                />
              </div>
            ))}
          </div>
          <p className="mt-2 text-[11px] leading-relaxed text-ink-faint">
            关闭的模块不会自动生成，也不参与「全部完成」的判断；之后仍可在详情页手动生成。
          </p>

          <div className="mt-4">
            <div className="mb-2 text-xs font-medium uppercase tracking-[0.14em] text-ink-faint">每模块数量上限</div>
            <div className="grid grid-cols-2 gap-3 sm:grid-cols-3">
              {LIMIT_FIELDS.map(({ module, key }) => (
                <label key={key} className="block">
                  <span className="mb-1 block text-xs text-ink-soft">{MODULE_TITLES[module]}</span>
                  <NumberField
                    min={1}
                    max={60}
                    value={draft.note_prefs[key] as number}
                    onCommit={(value) =>
                      patchDraft((d) => ({ ...d, note_prefs: { ...d.note_prefs, [key]: value } }))
                    }
                    aria-label={`${MODULE_TITLES[module]}数量上限`}
                  />
                </label>
              ))}
            </div>
            <p className="mt-2 text-[11px] leading-relaxed text-ink-faint">
              范围 1–60。输入过程中不会被打断，离开输入框或按回车后生效（超出范围会收敛到边界）。
            </p>
          </div>
        </SectionCard>

        {/* ------------------------------ Upload & storage ------------------------------ */}
        <SectionCard
          icon={<HardDrive className="size-4.5" />}
          title="上传与存储"
          description="限制上传体积与时长，控制中间文件是否保留。备份只需复制项目内 data/ 目录。"
        >
          <div className="grid gap-3 sm:grid-cols-2">
            <label className="block">
              <span className="mb-1.5 block text-xs font-medium text-ink-soft">单文件大小上限（MB）</span>
              <NumberField
                min={1}
                max={4096}
                step={64}
                value={draft.upload.max_file_mb}
                onCommit={(value) => patchDraft((d) => ({ ...d, upload: { ...d.upload, max_file_mb: value } }))}
                aria-label="单文件大小上限（MB）"
              />
            </label>
            <label className="block">
              <span className="mb-1.5 block text-xs font-medium text-ink-soft">音频时长上限（分钟）</span>
              <NumberField
                min={1}
                max={1440}
                step={10}
                value={draft.upload.max_duration_minutes}
                onCommit={(value) =>
                  patchDraft((d) => ({ ...d, upload: { ...d.upload, max_duration_minutes: value } }))
                }
                aria-label="音频时长上限（分钟）"
              />
            </label>
          </div>

          <div className="mt-4 space-y-2">
            <div className="flex items-start justify-between gap-4 rounded-2xl border border-line bg-paper/45 px-4 py-3">
              <div>
                <div className="text-sm font-medium text-ink">保留原始上传文件</div>
                <div className="mt-0.5 text-xs leading-relaxed text-ink-soft">
                  默认关闭：抽完播放音轨（audio.m4a）后删除原始文件，视频占用的空间会被释放。
                </div>
              </div>
              <Switch
                checked={draft.storage.retain_original}
                onCheckedChange={(checked) =>
                  patchDraft((d) => ({ ...d, storage: { ...d.storage, retain_original: checked } }))
                }
                aria-label="保留原始上传文件"
              />
            </div>
            <div className="flex items-start justify-between gap-4 rounded-2xl border border-line bg-paper/45 px-4 py-3">
              <div>
                <div className="text-sm font-medium text-ink">保留中间 ASR 音频（asr16k.wav）</div>
                <div className="mt-0.5 text-xs leading-relaxed text-ink-soft">
                  默认关闭：对齐与切句完成后自动清理 16 kHz 单声道 WAV；需要重转写时可以从 audio.m4a 重新生成。
                </div>
              </div>
              <Switch
                checked={draft.storage.keep_asr_wav}
                onCheckedChange={(checked) =>
                  patchDraft((d) => ({ ...d, storage: { ...d.storage, keep_asr_wav: checked } }))
                }
                aria-label="保留中间 ASR 音频"
              />
            </div>
          </div>

          <div className="mt-4 rounded-2xl border border-line bg-paper/50 p-4">
            <div className="mb-3 flex items-center justify-between">
              <span className="text-xs font-medium uppercase tracking-[0.14em] text-ink-faint">当前占用</span>
              <Button
                variant="ghost"
                size="xs"
                onClick={() => queryClient.invalidateQueries({ queryKey: ['system-storage'] })}
              >
                <RefreshCw className={cn('size-3', storageQuery.isFetching && 'animate-spin')} />
                刷新
              </Button>
            </div>
            {storage ? (
              <>
                <div className="grid grid-cols-2 gap-2.5 sm:grid-cols-4">
                  {[
                    { label: 'data/ 数据', value: formatBytes(storage.data_bytes) },
                    { label: 'library/ 媒体', value: formatBytes(storage.library_bytes) },
                    { label: 'models/ 模型', value: formatBytes(storage.models_bytes) },
                    { label: '磁盘剩余', value: formatBytes(storage.disk_free_bytes) },
                  ].map((stat) => (
                    <div key={stat.label} className="rounded-xl bg-card/80 px-3 py-2.5">
                      <div className="text-[10.5px] uppercase tracking-wider text-ink-faint">{stat.label}</div>
                      <div className="mt-0.5 font-serif text-lg font-semibold text-ink">{stat.value}</div>
                    </div>
                  ))}
                </div>
                <div className="mt-2.5 break-all font-mono text-[10.5px] leading-relaxed text-ink-faint">
                  data: {storage.data_dir} · 共 {storage.episode_count} 期 · 备份 = 复制 data/ 目录
                </div>
              </>
            ) : (
              <div className="shimmer h-14 rounded-xl" />
            )}
          </div>
        </SectionCard>

        <div className="rounded-2xl border border-line/80 bg-card/50 px-4 py-3.5 text-[11.5px] leading-relaxed text-ink-faint">
          <span className="font-medium text-ink-soft">隐私与版权：</span>
          音频、字幕、笔记全部保存在本机 data/；只有转写文本会发送给你配置的 LLM 服务商用于生成笔记。应用不会抓取任何站外内容，请只处理你本人上传或已获授权使用的内容。
        </div>
      </div>

      {/* Sticky save bar */}
      {dirty && (
        <div className="pointer-events-none fixed inset-x-0 bottom-4 z-40 flex justify-center px-4">
          <div className="pointer-events-auto flex items-center gap-2 rounded-full border border-line bg-card/95 py-2 pl-4 pr-2 shadow-lift backdrop-blur-xl">
            <span className="flex items-center gap-2 text-sm text-ink-soft">
              <span className="size-2 animate-pulse rounded-full bg-accent" />
              有未保存的更改
            </span>
            <Button
              variant="ghost"
              size="sm"
              disabled={saveMutation.isPending}
              onClick={() => setDraft(settings ? structuredClone(settings) : null)}
            >
              放弃
            </Button>
            <Button size="sm" disabled={saveMutation.isPending} onClick={() => saveMutation.mutate(draft)}>
              {saveMutation.isPending && <Loader2 className="size-3.5 animate-spin" />}
              保存设置
            </Button>
          </div>
        </div>
      )}

      {/* Profile add/edit dialog */}
      <ProfileDialog
        open={profileDialogOpen}
        onOpenChange={(open) => {
          setProfileDialogOpen(open)
          if (!open) setEditingProfile(null)
        }}
        editing={editingProfile}
        onSave={handleSaveProfile}
        saving={profilesMutation.isPending}
      />

      {/* Delete profile dialog */}
      <Dialog open={!!deleteTarget} onOpenChange={(open) => !open && setDeleteTarget(null)}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle>删除 Profile「{deleteTarget?.name}」？</DialogTitle>
            <DialogDescription>
              会同时删除保存在本机的 API Key。
              {deleteTarget && deleteTarget.id === activeId && profiles.length > 1
                ? ' 它是当前启用的 Profile，删除后会自动切换到列表中的下一个。'
                : ''}
              {profiles.length === 1 ? ' 删除后将没有可用的 LLM Profile，笔记生成会暂停直到再次添加。' : ''}
            </DialogDescription>
          </DialogHeader>
          <DialogFooter>
            <Button variant="ghost" onClick={() => setDeleteTarget(null)}>
              取消
            </Button>
            <Button
              variant="danger"
              disabled={profilesMutation.isPending}
              onClick={() => {
                if (!deleteTarget) return
                const next = profiles.filter((p) => p.id !== deleteTarget.id)
                const nextActive = activeId === deleteTarget.id ? (next[0]?.id ?? null) : activeId
                const name = deleteTarget.name
                commitProfiles(next, nextActive, `已删除 ${name}`, () => setDeleteTarget(null))
              }}
            >
              {profilesMutation.isPending && <Loader2 className="size-4 animate-spin" />}
              删除
            </Button>
          </DialogFooter>
        </DialogContent>
      </Dialog>
    </div>
  )
}
