<script setup>
import { computed, nextTick, onMounted, onUnmounted, ref, watch } from 'vue'
import { ChevronDown, ChevronUp, FileText, Search } from 'lucide-vue-next'
import AdminDialog from './AdminDialog.vue'
import { get } from '../api.js'

const props = defineProps({ library: { type: Object, required: true }, initialId: String })
defineEmits(['close'])
const path = 'knowledge-bases/' + encodeURIComponent(props.library.id) + '/documents'
const docs = ref([]), selected = ref(''), content = ref(null)
const loading = ref(true), error = ref(''), filter = ref(''), query = ref('')
const highlight = ref(), cursor = ref(0)
const filtered = computed(() => docs.value.filter(d => d.name.toLowerCase().includes(filter.value.trim().toLowerCase())))
const text = computed(() => content.value?.text || '')
const term = computed(() => query.value.trim())
const matches = computed(() => {
  if (!term.value) return []
  const offsets = []
  const source = text.value
  for (let i = source.indexOf(term.value); i !== -1; i = source.indexOf(term.value, i + term.value.length))
    offsets.push(i)
  return offsets
})
const offset = computed(() => matches.value[cursor.value] ?? -1)
function jump(delta) {
  const count = matches.value.length
  if (count) cursor.value = (cursor.value + delta + count) % count
}
watch(term, () => { cursor.value = 0 })
watch([term, offset], async () => {
  await nextTick()
  highlight.value?.scrollIntoView({ block: 'center' })
})

let revision = 0
onUnmounted(() => { revision++ })
async function openDoc(id) {
  const current = ++revision
  selected.value = id
  content.value = null
  query.value = error.value = ''
  try {
    const result = await get(path + '/' + encodeURIComponent(id) + '/content')
    if (current === revision) content.value = result
  } catch (e) {
    if (current === revision) error.value = e.message
  }
}
async function load() {
  const current = ++revision
  loading.value = true
  error.value = ''
  docs.value = []
  content.value = null
  try {
    const items = []
    for (let n = 1; ; n++) {
      const data = await get(path + '?size=100&page=' + n)
      if (current !== revision) return
      items.push(...data.items)
      if (!data.items.length || items.length >= data.total) break
    }
    docs.value = items.filter(d => d.status === 'ready')
    loading.value = false
    const target = docs.value.find(d => d.id === props.initialId) || docs.value[0]
    if (target) openDoc(target.id)
  } catch (e) {
    if (current !== revision) return
    loading.value = false
    error.value = e.message
  }
}
onMounted(load)
</script>

<template>
  <AdminDialog class="reader-dialog" :title="library.name" @close="$emit('close')">
    <div v-if="loading" role="status" class="reader-note">正在读取文档目录…</div>
    <div v-else-if="!docs.length" class="reader-note">
      <p v-if="error" role="alert">{{ error }}</p>
      <p v-else>暂无可阅读的文档。上传并解析完成后，正文会显示在这里。</p>
      <button class="link" @click="load">刷新目录</button>
    </div>
    <div v-else class="reader-layout">
      <nav aria-label="文档目录" class="reader-list">
        <div class="list-title">文档目录 <span>{{ docs.length }}</span></div>
        <input v-model="filter" type="search" placeholder="搜索文档名" aria-label="搜索文档名" />
        <div class="reader-files">
          <button v-for="doc in filtered" :key="doc.id" class="link reader-file"
            :aria-current="doc.id === selected ? 'true' : undefined" @click="openDoc(doc.id)">
            <FileText :size="16" />{{ doc.name }}
          </button>
          <p v-if="!filtered.length" class="tip">没有匹配的文档</p>
        </div>
      </nav>
      <select class="reader-picker" :value="selected" aria-label="切换文档" @change="openDoc($event.target.value)">
        <option v-for="doc in docs" :key="doc.id" :value="doc.id">{{ doc.name }}</option>
      </select>
      <section class="reader-main" aria-label="文档正文">
        <div v-if="error" class="reader-note">
          <p role="alert">{{ error }}</p>
          <button class="link" @click="load">刷新目录</button>
        </div>
        <div v-else-if="!content" class="reader-note" role="status">正在读取正文…</div>
        <template v-else>
          <div class="reader-search">
            <Search :size="16"/>
            <input v-model="query" type="search" placeholder="在本文中查找" aria-label="在本文中查找"
              @keydown.enter.prevent="jump($event.shiftKey ? -1 : 1)" />
            <span v-if="term" class="reader-count" role="status">{{ matches.length ? (cursor + 1) + ' / ' + matches.length : '无匹配' }}</span>
            <button class="icon-btn" aria-label="上一处" :disabled="!matches.length" @click="jump(-1)"><ChevronUp/></button>
            <button class="icon-btn" aria-label="下一处" :disabled="!matches.length" @click="jump(1)"><ChevronDown/></button>
          </div>
          <div class="reader-scroll" tabindex="0">
            <h3>{{ content.name }}</h3>
            <div class="reader-meta">{{ content.source === 'parsed' ? '解析全文' : '按入库顺序合并片段' }} · {{ text.length.toLocaleString() }} 字符</div>
            <div class="reader-text" v-if="offset < 0">{{ text }}</div>
            <div class="reader-text" v-else>{{ text.slice(0, offset) }}<mark ref="highlight">{{ text.slice(offset, offset + term.length) }}</mark>{{ text.slice(offset + term.length) }}</div>
          </div>
        </template>
      </section>
    </div>
  </AdminDialog>
</template>
