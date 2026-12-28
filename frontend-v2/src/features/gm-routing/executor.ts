/**
 * user GM 的浏览器端执行器：消费服务端下发的生成任务，在 GM 自己的机器上
 * 完成「文本进出模型」（本地推理服务 / GM 自己的 API key），仅把结果回传
 * 服务端。执行器配置只存本浏览器 localStorage，绝不随请求或存档外泄。
 *
 * 本地推理服务的跨源访问（浏览器 → 127.0.0.1）需要推理服务允许 CORS：
 * - Ollama：设置环境变量 OLLAMA_ORIGINS=*（或对局页源）后重启
 * - LM Studio：Server 设置中开启 CORS（Enable CORS）
 */
import type { GameSsePayload, GameSseRelayTaskParams } from '@/composables/gameSse'
import { api } from '@/api/client'

const STORAGE_KEY = 'gm-relay-executor-v1'

export interface GmExecutorConfig {
  enabled: boolean
  baseUrl: string
  model: string
  checkModel: string
  apiKey: string
}

export function defaultExecutorConfig(): GmExecutorConfig {
  return { enabled: false, baseUrl: 'http://127.0.0.1:11434/v1', model: '', checkModel: '', apiKey: '' }
}

export function loadExecutorConfig(): GmExecutorConfig {
  try {
    const raw = window.localStorage.getItem(STORAGE_KEY)
    if (!raw) return defaultExecutorConfig()
    const parsed = JSON.parse(raw) as Partial<GmExecutorConfig>
    return {
      enabled: parsed.enabled === true,
      baseUrl: typeof parsed.baseUrl === 'string' && parsed.baseUrl ? parsed.baseUrl : defaultExecutorConfig().baseUrl,
      model: typeof parsed.model === 'string' ? parsed.model : '',
      checkModel: typeof parsed.checkModel === 'string' ? parsed.checkModel : '',
      apiKey: typeof parsed.apiKey === 'string' ? parsed.apiKey : '',
    }
  } catch {
    return defaultExecutorConfig()
  }
}

export function saveExecutorConfig(config: GmExecutorConfig): void {
  window.localStorage.setItem(STORAGE_KEY, JSON.stringify(config))
}

export function executorReady(config: GmExecutorConfig): boolean {
  return config.enabled && !!config.baseUrl.trim() && !!config.model.trim()
}

interface OpenAiChatResponse {
  choices?: Array<{
    message?: {
      content?: string | null
      tool_calls?: Array<{
        function?: { name?: string; arguments?: string }
      }>
    }
  }>
  usage?: { total_tokens?: number }
}

function chatUrl(baseUrl: string): string {
  return `${baseUrl.trim().replace(/\/+$/, '')}/chat/completions`
}

function authHeaders(apiKey: string): Headers {
  const headers = new Headers()
  headers.set('Content-Type', 'application/json')
  if (apiKey.trim()) headers.set('Authorization', `Bearer ${apiKey.trim()}`)
  return headers
}

/** 任务 → GM 本地模型的模型名（检定任务可用不同的小模型）。 */
function modelForTask(config: GmExecutorConfig, kind: string): string {
  return kind === 'check' && config.checkModel.trim() ? config.checkModel.trim() : config.model.trim()
}

async function postChat(
  config: GmExecutorConfig,
  kind: string,
  body: Record<string, unknown>,
  deadlineTs: number,
): Promise<OpenAiChatResponse> {
  const timeoutMs = Math.max(5_000, deadlineTs * 1000 - Date.now() - 2_000)
  const controller = new AbortController()
  const timer = window.setTimeout(() => controller.abort(), Math.min(timeoutMs, 600_000))
  try {
    const response = await fetch(chatUrl(config.baseUrl), {
      method: 'POST',
      headers: authHeaders(config.apiKey),
      body: JSON.stringify({ model: modelForTask(config, kind), ...body }),
      signal: controller.signal,
    })
    if (!response.ok) {
      const detail = await response.text().catch(() => '')
      throw new Error(`本地推理服务 HTTP ${response.status}${detail ? `: ${detail.slice(0, 200)}` : ''}`)
    }
    return await response.json() as OpenAiChatResponse
  } finally {
    window.clearTimeout(timer)
  }
}

export interface GmRelayOutcome {
  content?: string
  tool_calls?: Array<{ name: string; arguments: Record<string, unknown> }>
  total_tokens?: number
}

/** 用 GM 本地执行器跑一个下发任务；失败抛错（调用方转手动兜底）。 */
export async function runRelayTask(
  config: GmExecutorConfig,
  task: GameSsePayload,
): Promise<GmRelayOutcome> {
  const params: GameSseRelayTaskParams = task.params || {}
  const system = String(params.system_prompt || '')
  const user = String(params.user_message || '')
  const deadline = Number(task.deadline_ts || 0) || (Date.now() / 1000 + 240)
  const messages = [
    ...(system ? [{ role: 'system', content: system }] : []),
    { role: 'user', content: user },
  ]
  if (Array.isArray(params.tools) && params.tools.length) {
    // 工具规划任务：透传 tools / tool_choice，规整 tool_calls 回传。
    const response = await postChat(config, String(task.kind || 'other'), {
      messages,
      tools: params.tools,
      tool_choice: params.tool_choice === 'auto' ? 'auto' : 'required',
      temperature: typeof params.temperature === 'number' ? params.temperature : 0.1,
      max_tokens: typeof params.max_tokens === 'number' ? params.max_tokens : 4096,
    }, deadline)
    const message = response.choices?.[0]?.message
    const calls = (message?.tool_calls || [])
      .map((call) => {
        const name = String(call.function?.name || '')
        let args: Record<string, unknown> = {}
        try { args = JSON.parse(call.function?.arguments || '{}') as Record<string, unknown> } catch { args = {} }
        return { name, arguments: args }
      })
      .filter((call) => call.name)
    if (!calls.length) throw new Error('本地模型未返回工具调用')
    return { tool_calls: calls, total_tokens: response.usage?.total_tokens || 0 }
  }
  const response = await postChat(config, String(task.kind || 'other'), {
    messages,
    temperature: typeof params.temperature === 'number' ? params.temperature : 0.7,
    max_tokens: typeof params.max_tokens === 'number' ? params.max_tokens : 4096,
    ...(params.json_mode ? { response_format: { type: 'json_object' } } : {}),
  }, deadline)
  const content = response.choices?.[0]?.message?.content
  if (typeof content !== 'string' || !content.trim()) {
    throw new Error('本地模型未返回正文')
  }
  return { content, total_tokens: response.usage?.total_tokens || 0 }
}

/** 把执行结果回传服务端（带认证；服务端校验 GM 本人身份）。
 * 工具规划任务走独立端点（tool_calls 结构不同）。 */
export async function submitRelayResult(
  gameKey: string,
  taskId: string,
  outcome: GmRelayOutcome,
): Promise<void> {
  const suffix = outcome.tool_calls ? 'tools-result' : 'result'
  await api(`/games/${encodeURIComponent(gameKey)}/gm-relay/tasks/${encodeURIComponent(taskId)}/${suffix}`, {
    method: 'POST',
    body: JSON.stringify({ ...outcome }),
  })
}

export async function submitRelayError(gameKey: string, taskId: string, error: string): Promise<void> {
  await api(`/games/${encodeURIComponent(gameKey)}/gm-relay/tasks/${encodeURIComponent(taskId)}/result`, {
    method: 'POST',
    body: JSON.stringify({ ok: false, error }),
  })
}
