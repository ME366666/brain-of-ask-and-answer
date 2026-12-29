<script setup>
import { ref, computed, watch } from 'vue'
import { ArrowUpRight, BriefcaseBusiness, CalendarDays, ClipboardList, Clock3, FileText,
  RefreshCw, ShieldCheck, Wrench, Radio } from 'lucide-vue-next'
import PixelBot from './PixelBot.vue'

const props = defineProps(['kb','ready','samples','busy','empty'])
const emit = defineEmits(['ask','refresh'])
const offset = ref(0)
const visible = computed(() => {
  const qs = props.samples
  return [...qs.slice(offset.value), ...qs.slice(0,offset.value)].slice(0,3)
})
function symbol(q) {
  if (q.includes('ERR')) return Wrench
  if (q.includes('NET')) return Radio
  if (q.includes('工资') || q.includes('出差')) return BriefcaseBusiness
  if (q.includes('打卡')) return Clock3
  if (q.includes('审批')) return ShieldCheck
  if (q.includes('材料')) return ClipboardList
  if (q.includes('假')) return CalendarDays
  return FileText
}
watch(() => props.kb, () => { offset.value = 0 })
</script>

<template>
  <div :class="empty ? 'welcome' : 'dock'">
    <div v-if="empty" class="hello">
      <PixelBot />
      <h1>{{ ready ? '今天想了解什么？' : '还没有可用的知识库' }}</h1>
      <template v-if="!ready">
        <p>请在「账号与授权」查看账号 ID，联系管理员获取访问权限。</p>
        <button class="link" @click="emit('refresh')"><RefreshCw :size="15"/>刷新权限</button>
      </template>
    </div>
    <slot />
    <div class="suggestions" v-if="empty && ready && samples.length">
      <div class="tips-heading">
        <span>试试这样问</span>
        <button v-if="samples.length>3" @click="offset=(offset+3)%samples.length"><RefreshCw :size="13" />换一批</button>
      </div>
      <div class="examples">
        <button v-for="q in visible" :key="q" :disabled="busy" @click="emit('ask',q)">
          <component :is="symbol(q)" :size="17"/><span>{{q}}</span><ArrowUpRight :size="16" />
        </button>
      </div>
    </div>
  </div>
</template>
