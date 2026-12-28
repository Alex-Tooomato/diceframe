<script setup lang="ts">
import { computed } from 'vue'
import { useAppLocale } from '@/lib/i18n'
import { gmRoutingCopy } from './copy'
import { useGmRelayExecutor } from './executor'

const { locale } = useAppLocale()
const copy = computed(() => gmRoutingCopy[locale.value])
const executor = useGmRelayExecutor({ gameKey: () => '', isGm: () => true, tasks: () => ({ seq: 0, task: null }) })
</script>

<template>
  <section class="gm-routing-executor">
    <h3>{{ copy.executorTitle }}</h3>
    <p>{{ copy.executorIntro }}</p>
    <label>
      <input v-model="executor.config.enabled" type="checkbox" />
      <span>{{ copy.executorEnabled }}</span>
    </label>
    <label>
      <span>{{ copy.executorBaseUrl }}</span>
      <input v-model="executor.config.baseUrl" autocomplete="off" spellcheck="false" />
    </label>
    <label>
      <span>{{ copy.executorModel }}</span>
      <input v-model="executor.config.model" autocomplete="off" spellcheck="false" />
    </label>
    <label>
      <span>{{ copy.executorCheckModel }}</span>
      <input v-model="executor.config.checkModel" autocomplete="off" spellcheck="false" />
    </label>
    <small>{{ copy.executorCheckModelHint }}</small>
    <label>
      <span>{{ copy.executorApiKey }}</span>
      <input v-model="executor.config.apiKey" type="password" autocomplete="off" />
    </label>
    <small>{{ copy.executorApiKeyHint }}</small>
    <p>{{ copy.executorCorsHint }}</p>
    <div>
      <button type="button" :disabled="executor.busy.value" @click="executor.save()">{{ copy.executorSave }}</button>
      <button type="button" :disabled="executor.busy.value" @click="executor.testEndpoint()">{{ copy.executorTest }}</button>
    </div>
    <p v-if="executor.status.value" role="status">{{ executor.status.value }}</p>
    <p v-if="executor.error.value" role="alert">{{ executor.error.value }}</p>
  </section>
</template>
