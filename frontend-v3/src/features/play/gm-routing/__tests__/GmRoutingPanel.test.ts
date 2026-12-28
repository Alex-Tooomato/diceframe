import { mount, flushPromises } from '@vue/test-utils'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { i18n } from '../../../../i18n'
import GmRoutingPanel from '../GmRoutingPanel.vue'
import { emptyUserSettings, parseGmRoutingResponse, settingsPayload } from '../../../gm-routing/types'

const apiMock = vi.hoisted(() => ({ call: vi.fn() }))
vi.mock('@/api/client', () => ({ api: apiMock.call }))
const modalStub = {
  props: { open: Boolean, title: String },
  template: '<div v-if="open"><h2>{{ title }}</h2><slot /></div>',
}

function view(overrides: Record<string, unknown> = {}) {
  return {
    ok: true, revision: 2, mode: 'user',
    user: { executor_label: 'My machine · qwen', fallback_to_server: true },
    effective: { source: 'user', reason: '', user_gm_online: true, executor: 'client' },
    application: { provider_ref: 'srv', model: 'big', check_model_enabled: false, check_provider_ref: '', check_model: '' },
    ...overrides,
  }
}

function render(isGm = true, preview = false) {
  return mount(GmRoutingPanel, { global: { plugins: [i18n], stubs: { DfModal: modalStub } }, props: {
    gameKey: 'web|room|bot', isGm: isGm, preview,
  } })
}
afterEach(() => { vi.clearAllMocks() })

describe('GM routing panel', () => {
  it('shows the effective GM source, model and online state', async () => {
    i18n.global.locale.value = 'zh-CN'
    apiMock.call.mockResolvedValue(view())
    const wrapper = render(); await flushPromises()
    expect(wrapper.text()).toContain('user GM（你的浏览器）')
    expect(wrapper.text()).toContain('My machine · qwen')
    expect(wrapper.text()).toContain('在线')
    wrapper.unmount()
  })

  it('explains the server takeover while the user GM is offline', async () => {
    apiMock.call.mockResolvedValue(view({
      effective: { source: 'server', reason: 'gm_offline', user_gm_online: false, executor: 'client' },
    }))
    const wrapper = render(); await flushPromises()
    expect(wrapper.text()).toContain('服务端模型')
    expect(wrapper.text()).toContain('离线')
    expect(wrapper.text()).toContain('user GM 离线')
    wrapper.unmount()
  })

  it('saves mode and executor label with the captured revision', async () => {
    apiMock.call.mockResolvedValue(view())
    const wrapper = render(); await flushPromises()
    await wrapper.get('button').trigger('click') // configure
    await wrapper.get('[data-testid="gm-executor-label"]').setValue('5070Ti · Qwen')
    await wrapper.get('[data-testid="gm-routing-save"]').trigger('submit'); await flushPromises()
    const mutation = apiMock.call.mock.calls.find(call => call[1]?.method === 'PUT')
    expect(mutation?.[0]).toBe('/games/web%7Croom%7Cbot/gm-routing')
    expect(JSON.parse(mutation?.[1]?.body)).toEqual({
      expected_revision: 2,
      settings: {
        mode: 'user',
        user: { executor_label: '5070Ti · Qwen', fallback_to_server: true },
      },
    })
    wrapper.unmount()
  })

  it.each([[false, false], [true, true]])('does not fetch or display routing outside the GM seat', async (gm, preview) => {
    const wrapper = render(gm, preview); await flushPromises()
    expect(apiMock.call).not.toHaveBeenCalled()
    expect(wrapper.find('[data-testid="gm-routing"]').exists()).toBe(false)
    wrapper.unmount()
  })
})

describe('GM routing payload helpers', () => {
  it('keeps server mode free of user settings and trims executor labels', () => {
    expect(settingsPayload({ mode: 'server', user: { executor_label: 'x', fallback_to_server: false } }))
      .toEqual({ mode: 'server', user: null })
    expect(settingsPayload({
      mode: 'user',
      user: { executor_label: 'x'.repeat(100), fallback_to_server: false },
    })).toEqual({
      mode: 'user',
      user: { executor_label: 'x'.repeat(80), fallback_to_server: false },
    })
  })

  it('rejects malformed projections instead of rendering partial state', () => {
    expect(() => parseGmRoutingResponse({ ok: true })).toThrow()
    expect(() => parseGmRoutingResponse(view({ application: 'nope' }))).toThrow()
    expect(() => parseGmRoutingResponse(view({ effective: { source: 'ghost', reason: '', user_gm_online: true, executor: 'client' } }))).toThrow()
    expect(parseGmRoutingResponse(view()).revision).toBe(2)
  })
})
