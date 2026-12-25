import { useEffect, useState } from 'react'
import { CheckCircle2, Eye, EyeOff, Loader2, PlugZap, XCircle } from 'lucide-react'
import { cn } from '@/lib/utils'
import type { JsonMode, LLMProfile, TestConnectionResult } from '@/types'
import { testLLM } from '@/lib/api'
import { Button } from '@/components/ui/button'
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog'

const PRESETS: Array<{ label: string; name: string; base_url: string; model: string }> = [
  { label: 'DeepSeek', name: 'DeepSeek', base_url: 'https://api.deepseek.com/v1', model: 'deepseek-chat' },
  {
    label: '通义千问',
    name: 'Qwen',
    base_url: 'https://dashscope.aliyuncs.com/compatible-mode/v1',
    model: 'qwen-plus',
  },
  { label: 'OpenRouter', name: 'OpenRouter', base_url: 'https://openrouter.ai/api/v1', model: '' },
  { label: 'OpenAI', name: 'OpenAI', base_url: 'https://api.openai.com/v1', model: 'gpt-4o-mini' },
  { label: '本地 Ollama', name: 'Ollama', base_url: 'http://127.0.0.1:11434/v1', model: 'qwen2.5:7b' },
]

interface ProfileDialogProps {
  open: boolean
  onOpenChange: (open: boolean) => void
  editing: LLMProfile | null
  onSave: (profile: LLMProfile) => void
  saving: boolean
}

export function ProfileDialog({ open, onOpenChange, editing, onSave, saving }: ProfileDialogProps) {
  const [name, setName] = useState('')
  const [baseUrl, setBaseUrl] = useState('')
  const [apiKey, setApiKey] = useState('')
  const [showKey, setShowKey] = useState(false)
  const [model, setModel] = useState('')
  const [temperature, setTemperature] = useState(0.3)
  const [jsonMode, setJsonMode] = useState<JsonMode>('auto')
  const [timeoutS, setTimeoutS] = useState(120)
  const [maxTokens, setMaxTokens] = useState(8192)
  const [testing, setTesting] = useState(false)
  const [testResult, setTestResult] = useState<TestConnectionResult | null>(null)
  const [formError, setFormError] = useState<string | null>(null)

  useEffect(() => {
    if (!open) return
    setFormError(null)
    setTestResult(null)
    setTesting(false)
    setShowKey(false)
    if (editing) {
      setName(editing.name)
      setBaseUrl(editing.base_url)
      setModel(editing.model)
      setApiKey('')
      setTemperature(editing.temperature)
      setJsonMode(editing.json_mode)
      setTimeoutS(editing.timeout_s)
      setMaxTokens(editing.max_output_tokens)
    } else {
      setName('DeepSeek')
      setBaseUrl('https://api.deepseek.com/v1')
      setModel('deepseek-chat')
      setApiKey('')
      setTemperature(0.3)
      setJsonMode('auto')
      setTimeoutS(120)
      setMaxTokens(8192)
    }
  }, [open, editing])

  const applyPreset = (preset: (typeof PRESETS)[number]) => {
    setName(preset.name)
    setBaseUrl(preset.base_url)
    setModel(preset.model)
  }

  const buildDraft = (): LLMProfile => ({
    id: editing?.id || '',
    name: name.trim() || '未命名配置',
    base_url: baseUrl.trim(),
    model: model.trim(),
    api_key: apiKey.trim() ? apiKey.trim() : (editing?.api_key || ''),
    temperature: Number.isFinite(temperature) ? temperature : 0.3,
    json_mode: jsonMode,
    timeout_s: Number.isFinite(timeoutS) ? timeoutS : 120,
    max_output_tokens: Number.isFinite(maxTokens) ? maxTokens : 8192,
    has_api_key: editing?.has_api_key,
  })

  const validate = (): string | null => {
    if (!baseUrl.trim().startsWith('http://') && !baseUrl.trim().startsWith('https://')) {
      return 'Base URL 需以 http:// 或 https:// 开头'
    }
    if (!model.trim()) return '请填写模型名（例如 deepseek-chat）'
    if (!Number.isFinite(temperature) || temperature < 0 || temperature > 2) return '温度需在 0–2 之间'
    if (!Number.isFinite(timeoutS) || timeoutS < 5 || timeoutS > 600) return '超时需在 5–600 秒之间'
    if (!Number.isFinite(maxTokens) || maxTokens < 256 || maxTokens > 65536) return '输出上限需在 256–65536 之间'
    return null
  }

  const handleTest = async () => {
    const error = validate()
    if (error) {
      setTestResult({ ok: false, message: error, latency_ms: null })
      return
    }
    setTesting(true)
    setTestResult(null)
    try {
      const result = await testLLM({ ...buildDraft() })
      setTestResult(result)
    } catch (err) {
      setTestResult({ ok: false, message: (err as Error).message || '测试失败', latency_ms: null })
    } finally {
      setTesting(false)
    }
  }

  const handleSubmit = () => {
    const error = validate()
    if (error) {
      setFormError(error)
      return
    }
    setFormError(null)
    onSave(buildDraft())
  }

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="max-w-xl">
        <DialogHeader>
          <DialogTitle>{editing ? '编辑 LLM Profile' : '新增 LLM Profile'}</DialogTitle>
          <DialogDescription>
            只使用 OpenAI 兼容的 <code className="rounded bg-ink/[0.06] px-1 font-mono text-[11px]">/chat/completions</code>{' '}
            协议；笔记只发送转写文本，不发送音视频。API Key 仅保存在本机 SQLite。
          </DialogDescription>
        </DialogHeader>

        <form
          className="space-y-4"
          onSubmit={(event) => {
            event.preventDefault()
            handleSubmit()
          }}
        >
          {!editing && (
            <div className="flex flex-wrap items-center gap-1.5">
              <span className="mr-1 text-[11px] text-ink-faint">快速填充</span>
              {PRESETS.map((preset) => (
                <button
                  key={preset.label}
                  type="button"
                  onClick={() => applyPreset(preset)}
                  className="rounded-full border border-line-strong bg-card/70 px-2.5 py-1 text-[11px] text-ink-soft transition hover:border-accent/50 hover:text-accent"
                >
                  {preset.label}
                </button>
              ))}
            </div>
          )}

          <div className="grid gap-3 sm:grid-cols-2">
            <label className="block sm:col-span-1">
              <span className="mb-1.5 block text-xs font-medium text-ink-soft">名称</span>
              <input className="field-input" value={name} onChange={(e) => setName(e.target.value)} placeholder="例如 DeepSeek" maxLength={80} />
            </label>
            <label className="block sm:col-span-1">
              <span className="mb-1.5 block text-xs font-medium text-ink-soft">模型名</span>
              <input className="field-input font-mono text-[13px]" value={model} onChange={(e) => setModel(e.target.value)} placeholder="deepseek-chat" />
            </label>
          </div>

          <label className="block">
            <span className="mb-1.5 block text-xs font-medium text-ink-soft">Base URL</span>
            <input
              className="field-input font-mono text-[13px]"
              value={baseUrl}
              onChange={(e) => setBaseUrl(e.target.value)}
              placeholder="https://api.deepseek.com/v1"
              spellCheck={false}
            />
            <span className="mt-1 block text-[11px] text-ink-faint">
              通常以 /v1 结尾；请求会发往 {'{base_url}'}/chat/completions
            </span>
          </label>

          <label className="block">
            <span className="mb-1.5 block text-xs font-medium text-ink-soft">API Key</span>
            <div className="relative">
              <input
                className="field-input pr-10 font-mono text-[13px]"
                type={showKey ? 'text' : 'password'}
                value={apiKey}
                onChange={(e) => setApiKey(e.target.value)}
                placeholder={
                  editing?.has_api_key
                    ? `已保存（${editing.api_key}），留空则保持不变`
                    : 'sk-...（本地模型可留空）'
                }
                autoComplete="off"
                spellCheck={false}
              />
              <button
                type="button"
                onClick={() => setShowKey((v) => !v)}
                className="absolute right-2.5 top-1/2 -translate-y-1/2 rounded-full p-1 text-ink-faint hover:text-ink"
                aria-label={showKey ? '隐藏 API Key' : '显示 API Key'}
              >
                {showKey ? <EyeOff className="size-4" /> : <Eye className="size-4" />}
              </button>
            </div>
          </label>

          <div className="grid gap-3 sm:grid-cols-2">
            <label className="block">
              <span className="mb-1.5 block text-xs font-medium text-ink-soft">JSON 模式</span>
              <select
                className="field-input"
                value={jsonMode}
                onChange={(e) => setJsonMode(e.target.value as JsonMode)}
              >
                <option value="auto">auto（推荐：自动降级探测）</option>
                <option value="json_schema">json_schema（严格结构）</option>
                <option value="json_object">json_object（JSON 对象）</option>
                <option value="text">text（纯文本提示）</option>
              </select>
            </label>
            <div className="grid grid-cols-3 gap-2">
              <label className="block">
                <span className="mb-1.5 block text-xs font-medium text-ink-soft">温度</span>
                <input
                  type="number"
                  step="0.1"
                  min={0}
                  max={2}
                  className="field-input no-spin px-2 font-mono text-[13px]"
                  value={Number.isFinite(temperature) ? temperature : ''}
                  onChange={(e) => setTemperature(e.target.valueAsNumber)}
                />
              </label>
              <label className="block">
                <span className="mb-1.5 block text-xs font-medium text-ink-soft">超时 s</span>
                <input
                  type="number"
                  min={5}
                  max={600}
                  className="field-input no-spin px-2 font-mono text-[13px]"
                  value={Number.isFinite(timeoutS) ? timeoutS : ''}
                  onChange={(e) => setTimeoutS(e.target.valueAsNumber)}
                />
              </label>
              <label className="block">
                <span className="mb-1.5 block text-xs font-medium text-ink-soft">输出上限</span>
                <input
                  type="number"
                  min={256}
                  max={65536}
                  step={256}
                  className="field-input no-spin px-2 font-mono text-[13px]"
                  value={Number.isFinite(maxTokens) ? maxTokens : ''}
                  onChange={(e) => setMaxTokens(e.target.valueAsNumber)}
                />
              </label>
            </div>
          </div>

          <div className="rounded-xl bg-paper/70 px-3 py-2 text-[11.5px] leading-relaxed text-ink-faint">
            auto 模式会先尝试 json_schema，再按需降级为 json_object 或纯文本提示，并按 Base URL + 模型缓存探测结果，适配不同厂商的兼容层。
          </div>

          {testResult && (
            <div
              className={cn(
                'flex items-start gap-2 rounded-xl px-3 py-2.5 text-xs leading-relaxed',
                testResult.ok ? 'bg-moss/[0.08] text-moss' : 'bg-danger/[0.08] text-danger',
              )}
            >
              {testResult.ok ? (
                <CheckCircle2 className="mt-0.5 size-4 shrink-0" />
              ) : (
                <XCircle className="mt-0.5 size-4 shrink-0" />
              )}
              <div className="min-w-0 break-words">
                <div className="font-medium">{testResult.message}</div>
                {testResult.ok && testResult.latency_ms !== null && (
                  <div className="mt-0.5 opacity-80">延迟约 {testResult.latency_ms} ms</div>
                )}
              </div>
            </div>
          )}

          {formError && <div className="rounded-xl bg-danger/[0.08] px-3 py-2 text-xs text-danger">{formError}</div>}

          <DialogFooter className="pt-1">
            <div className="flex flex-1 flex-col-reverse gap-2 sm:flex-row sm:justify-between">
              <Button variant="outline" onClick={handleTest} disabled={testing || saving}>
                {testing ? <Loader2 className="size-4 animate-spin" /> : <PlugZap className="size-4" />}
                {testing ? '测试中…' : '测试连接'}
              </Button>
              <div className="flex items-center justify-end gap-2">
                <Button variant="ghost" onClick={() => onOpenChange(false)} disabled={saving}>
                  取消
                </Button>
                <Button type="submit" disabled={saving}>
                  {saving && <Loader2 className="size-4 animate-spin" />}
                  保存 Profile
                </Button>
              </div>
            </div>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  )
}
