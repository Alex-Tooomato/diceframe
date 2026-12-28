<script setup lang="ts">
import GmExecutorSettings from './GmExecutorSettings.vue'
/**
 * GM routing editor: server GM or a browser-side user-GM executor.
 * Pure controlled component used by the create flow and play routing panel.
 */
import { computed } from 'vue'
import { useAppLocale } from '@/lib/i18n'
import { gmRoutingCopy } from './copy'
import { emptyUserSettings, type GmRoutingSettings, type GmUserSettings } from './types'

const props = defineProps<{
  modelValue: GmRoutingSettings
  serverProviderName?: string
  serverModel?: string
}>()
const emit = defineEmits<{ 'update:modelValue': [settings: GmRoutingSettings] }>()
const { locale } = useAppLocale()
const copy = computed(() => gmRoutingCopy[locale.value])
const user = computed<GmUserSettings>(() => props.modelValue.user || emptyUserSettings())

function update(patch: Partial<GmUserSettings>) {
  emit('update:modelValue', { ...props.modelValue, user: { ...user.value, ...patch } })
}
function setMode(mode: GmRoutingSettings['mode']) {
  if (mode === props.modelValue.mode) return
  emit('update:modelValue', mode === 'user' ? { mode, user: { ...user.value } } : { mode, user: null })
}
</script>

<template>
  <div class="gm-routing-editor" data-testid="gm-routing-editor">
    <div class="gm-routing-mode-cards">
      <button type="button" :class="{ active: modelValue.mode === 'server' }" data-testid="gm-mode-server" @click="setMode('server')">
        <strong>{{ copy.serverMode }}</strong>
        <small>{{ copy.serverModeHint }}</small>
      </button>
      <button type="button" :class="{ active: modelValue.mode === 'user' }" data-testid="gm-mode-user" @click="setMode('user')">
        <strong>{{ copy.userMode }}</strong>
        <small>{{ copy.userModeHint }}</small>
      </button>
    </div>

    <p v-if="modelValue.mode === 'server' && serverModel" class="gm-routing-server-note">
      {{ copy.applicationModel }}：{{ serverProviderName }} · {{ serverModel }}
    </p>

    <GmExecutorSettings v-if="modelValue.mode === 'user'" />

    <template v-if="modelValue.mode === 'user'">
      <label class="gm-routing-executor-label">
        <span>{{ copy.executorLabel }}</span>
        <input v-model="user.executor_label" maxlength="80" data-testid="gm-executor-label" :placeholder="copy.executorLabelHint" />
      </label>
      <label class="gm-routing-check"><input type="checkbox" :checked="user.fallback_to_server !== false" @change="update({ fallback_to_server: ($event.target as HTMLInputElement).checked })"><span>{{ copy.followServer }}</span></label>
      <small class="gm-routing-hint">{{ copy.followServerHint }}</small>
    </template>
  </div>
</template>

<style scoped>
.gm-routing-editor { display: grid; gap: .8rem; min-width: 0; }
.gm-routing-mode-cards { display: grid; grid-template-columns: repeat(auto-fit, minmax(200px, 1fr)); gap: .6rem; }
.gm-routing-mode-cards button { display: grid; gap: .3rem; padding: .7rem; text-align: left; border-radius: .5rem; border: 1px solid var(--border-color, #8884); background: transparent; cursor: pointer; }
.gm-routing-mode-cards button.active { border-color: var(--df-interactive, inherit); box-shadow: inset 0 0 0 1px var(--df-interactive, transparent); }
.gm-routing-mode-cards small { opacity: .75; }
.gm-routing-route label { display: grid; gap: .35rem; }
.gm-routing-route select { width: 100%; min-width: 0; padding: .5rem; border-radius: .4rem; }
.gm-routing-check { display: flex; gap: .5rem; align-items: center; }
.gm-routing-hint { opacity: .7; }
.gm-routing-server-note { opacity: .8; }
.gm-routing-error { color: var(--error-color, #bd5252); }
</style>
