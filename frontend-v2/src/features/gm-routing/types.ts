/** 本局 GM 路由 schema 2（user GM = 浏览器端执行器）的前端类型与响应解析。 */

export type GmRoutingMode = 'server' | 'user'

/**
 * user GM 配置只保留意图与开关：执行器（base_url / model / api_key）配置在
 * GM 自己的浏览器 localStorage（见 executor.ts），绝不随存档或请求落服务端。
 */
export interface GmUserSettings {
  executor_label: string
  fallback_to_server: boolean
}

export interface GmRoutingSettings {
  mode: GmRoutingMode
  user: GmUserSettings | null
}

export interface GmEffectiveView {
  source: 'user' | 'server'
  reason: string
  user_gm_online: boolean
  executor: 'client'
}

export interface GmRoutingResponse {
  ok: boolean
  revision: number
  mode: GmRoutingMode
  user: GmUserSettings | null
  effective: GmEffectiveView
  application: {
    provider_ref: string
    model: string
    check_model_enabled: boolean
    check_provider_ref: string
    check_model: string
  }
}

function record(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value)
}

function str(value: unknown): boolean {
  return typeof value === 'string'
}

function userSettings(value: unknown): GmUserSettings | null {
  if (value == null) return null
  if (!record(value) || !str(value.executor_label)
    || typeof value.fallback_to_server !== 'boolean') {
    throw new Error('Invalid GM user settings')
  }
  return {
    executor_label: String(value.executor_label),
    fallback_to_server: value.fallback_to_server === true,
  }
}

/** 严格解析服务端 project() 投影；结构不符直接抛错（面板显示加载失败）。 */
export function parseGmRoutingResponse(value: unknown): GmRoutingResponse {
  if (!record(value) || value.ok !== true || !Number.isInteger(value.revision)
    || (value.mode !== 'server' && value.mode !== 'user')
    || !record(value.effective) || !record(value.application)) {
    throw new Error('Invalid GM routing response')
  }
  const effective = value.effective
  if ((effective.source !== 'user' && effective.source !== 'server')
    || !str(effective.reason) || typeof effective.user_gm_online !== 'boolean') {
    throw new Error('Invalid GM routing effective view')
  }
  return {
    ok: true,
    revision: value.revision as number,
    mode: value.mode as GmRoutingMode,
    user: userSettings(value.user),
    effective: effective as unknown as GmEffectiveView,
    application: value.application as GmRoutingResponse['application'],
  }
}

export function emptyUserSettings(): GmUserSettings {
  return { executor_label: '', fallback_to_server: true }
}

/** 服务端 payload：user 模式只带执行器备注与回退开关。 */
export function settingsPayload(settings: GmRoutingSettings): GmRoutingSettings {
  if (settings.mode === 'server') return { mode: 'server', user: null }
  const user = settings.user || emptyUserSettings()
  return {
    mode: 'user',
    user: {
      executor_label: user.executor_label.slice(0, 80),
      fallback_to_server: user.fallback_to_server !== false,
    },
  }
}
