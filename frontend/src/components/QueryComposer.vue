<script setup>
import { computed, ref, nextTick, watch, onMounted, onUnmounted } from 'vue'
import { Check, Cloud, HardDrive, ArrowUp, ChevronDown, Layers3, LoaderCircle, X } from 'lucide-vue-next'

const props = defineProps(['ready', 'busy', 'health', 'error', 'mode', 'online'])
const emit = defineEmits(['send', 'dismiss', 'mode'])
const input = defineModel({ type: String, required: true })
const area = ref(), info = ref(), details = ref(false)
const model = computed(() => props.mode === 'extract' ? '离线模式' :
  props.mode === 'deepseek' ? 'DeepSeek Flash' : props.health?.model)
function choose(mode) {
  details.value = false
  emit('mode', mode)
}
watch(() => props.busy, () => { details.value = false })
const notice = computed(() => {
  if (props.mode === 'deepseek') return '问题和命中片段可能发送至 DeepSeek 并计费，请勿提交受限资料'
  if (props.health?.generation === 'qwen') return '问题和候选片段将发往百炼，请勿输入敏感信息'
  return ''
})
function resize() {
  if (!area.value) return
  area.value.style.height = 'auto'
  area.value.style.height = Math.min(168, Math.max(area.value.scrollHeight, 43)) + 'px'
}
function send() {
  details.value = false
  // A submit can arrive in the same tick as the final input event.
  emit('send', area.value.value)
}
function clickAway(e) {
  if (!info.value?.contains(e.target)) details.value = false
}
watch(input, () => nextTick(resize))
onMounted(() => document.addEventListener('pointerdown', clickAway))
onUnmounted(() => document.removeEventListener('pointerdown', clickAway))
defineExpose({focus: () => area.value?.focus()})
</script>

<template>
  <footer class="composer">
    <div v-if="error" role="alert" class="composer-error">
      {{ error }}<button @click="emit('dismiss')" aria-label="关闭提示" class="icon-btn"><X /></button>
    </div>
    <form class="prompt" @submit.prevent="send">
      <textarea ref="area" v-model="input" maxlength="1000" rows="1" aria-label="输入问题"
        :placeholder="ready ? '输入你的问题…' : '开通权限后即可提问'"
        :disabled="!ready" @keydown.enter.exact="e=>{if(!e.isComposing){e.preventDefault();send()}}" />
      <div class="prompt-tools">
        <div class="model" ref="info" @keydown.esc="details=false" @focusout="e=>{if(!info?.contains(e.relatedTarget)) details=false}">
          <button type="button" class="model-btn" title="切换回答模式" :disabled="busy"
            :aria-expanded="details" @click="details=!details">
            <Layers3 :size="16" /><span class="truncate">{{ model }}</span><ChevronDown :size="14"/>
          </button>
          <div class="model-info" v-if="details">
            <small class="mode-title">回答模式</small>
            <div v-if="mode !== 'qwen'" role="group" aria-label="选择回答模式">
              <button type="button" class="mode-option" :aria-pressed="mode==='deepseek'"
                :disabled="!online" @click="choose('deepseek')">
                <Cloud :size="17"/><span>DeepSeek Flash<small>{{online ? '在线规划、生成与复核' :
                  health?.deepseek_available ? '部分资料仅允许离线处理' : '服务端未启用或未配置密钥'}}</small></span>
                <Check v-if="mode==='deepseek'" :size="16"/>
              </button>
              <button type="button" class="mode-option" :aria-pressed="mode==='extract'" @click="choose('extract')">
                <HardDrive :size="17"/><span>离线模式<small>按原文摘录，不调用 DeepSeek</small></span>
                <Check v-if="mode==='extract'" :size="16"/>
              </button>
            </div>
            <p v-else>当前服务使用百炼检索与生成。</p>
          </div>
        </div>
        <button type="submit" class="send" :class="{filled:input.trim()}" :disabled="busy || !ready"
          :aria-label="busy ? '处理中' : '发送问题'" title="发送问题 (Enter)">
          <LoaderCircle v-if="busy" class="spin" :size="18" /><ArrowUp v-else :size="19" :stroke-width="2.25"/>
        </button>
      </div>
    </form>
    <small class="privacy" v-if="notice">{{notice}}</small>
  </footer>
</template>