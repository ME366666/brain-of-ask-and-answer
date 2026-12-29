<script setup>
import { computed, nextTick, onMounted, onUnmounted, ref } from 'vue'
import {
  BookOpen, Check, ChevronDown, Folder, FolderOpen, LogOut,
  PanelLeft, Search, SquarePen, X
} from 'lucide-vue-next'
import { profile } from '../auth.js'
import SessionRow from './SessionRow.vue'

const props = defineProps(['bases', 'kb', 'history', 'sid', 'side', 'busy'])
const emit = defineEmits(['reset', 'select', 'open', 'delete', 'toggle', 'close', 'logout', 'admin'])
const search = ref(''), finder = ref(), field = ref()
const showLibraries = ref(true), showRecent = ref(true)
const filtered = computed(() => {
  const term = search.value.trim().toLocaleLowerCase()
  return props.history.filter(s => (s.title + ' ' + library(s.kb_id)).toLocaleLowerCase().includes(term))
})
const role = computed(() => ({ admin: '管理员', demo: '演示账号' }[profile.value?.role] || '员工'))
const library = id => props.bases.find(b => b.id === id)?.name || id

function when(value) {
  const date = new Date(value)
  if (isNaN(date)) return ''
  const today = new Date()
  if (date.toDateString() === today.toDateString())
    return date.toLocaleTimeString('zh-CN', { hour: '2-digit', minute: '2-digit', hour12: false })
  today.setDate(today.getDate()-1)
  return today.toDateString() === date.toDateString() ? '昨天' : (date.getMonth()+1) + '/' + date.getDate()
}

async function find() {
  if (props.busy || document.querySelector('dialog[open]')) return
  search.value = ''
  finder.value.showModal()
  await nextTick()
  field.value?.focus()
}
function choose(item) {
  if (!item || props.busy) return
  finder.value.close()
  emit('open', item)
}
function shortcut(e) {
  if (e.key === 'Escape' && !document.querySelector('dialog[open]')) emit('close')
  if (e.key.toLowerCase() === 'k' && (e.ctrlKey || e.metaKey) && !e.isComposing) {
    e.preventDefault()
    find()
  }
}
onMounted(() => window.addEventListener('keydown', shortcut))
onUnmounted(() => window.removeEventListener('keydown', shortcut))
</script>

<template>
  <button v-if="side" class="veil" aria-label="关闭会话列表" @click="emit('close')"></button>
  <aside class="sidebar" :class="{ visible: side }" aria-label="工作区">
    <div class="brand">
      <span class="brand-icon"><BookOpen :size="17" /></span>问答大脑
      <button class="icon-btn collapse" title="收起侧栏" aria-label="收起侧栏" @click="emit('toggle')"><PanelLeft /></button>
    </div>
    <div class="commands">
      <button class="side-row new" :disabled="busy" @click="emit('reset')"><SquarePen />新建会话</button>
      <button class="side-row" :disabled="busy" @click="find"><Search />搜索会话<kbd>Ctrl K</kbd></button>
    </div>
    <div class="side-scroll">
      <button class="section-title" :aria-expanded="showLibraries" @click="showLibraries=!showLibraries">
        知识库<ChevronDown :size="14" />
      </button>
      <div v-show="showLibraries" class="libraries">
        <p v-if="!bases.length" class="hint">暂无授权知识库</p>
        <button v-for="b in bases" :key="b.id" class="side-row" :class="{selected:kb===b.id}"
          :aria-current="kb===b.id" :disabled="busy" :title="b.name" @click="emit('select', b.id)">
          <component :is="kb===b.id ? FolderOpen : Folder" />
          <span class="truncate">{{ b.name }}</span><Check v-if="kb===b.id" class="check" />
        </button>
      </div>
      <button class="section-title" :aria-expanded="showRecent" @click="showRecent=!showRecent">
        最近会话<ChevronDown :size="14" />
      </button>
      <nav aria-label="最近会话" v-show="showRecent">
        <p class="hint" v-if="!history.length">暂无会话记录</p>
        <SessionRow v-for="s in history" :key="s.id" :item="s" :library="library(s.kb_id)"
                    :current="sid===s.id" :busy="busy" @open="emit('open',s)" @delete="emit('delete',s)">
          <time>{{ when(s.created) }}</time>
        </SessionRow>
      </nav>
    </div>
    <div class="identity">
      <button class="profile" :disabled="busy" @click="emit('admin')" title="账号与授权">
        <span class="avatar">{{ profile?.username?.slice(0,1).toUpperCase() }}</span>
        <span class="who"><b class="truncate">{{ profile?.username }}</b><small>{{ role }}</small></span>
      </button>
      <button class="icon-btn" aria-label="退出登录" title="退出登录" @click="emit('logout')"><LogOut /></button>
    </div>
  </aside>

  <dialog class="finder" ref="finder" aria-label="搜索会话" @click.self="finder.close()">
    <div class="finder-input">
      <Search :size="19" />
      <input ref="field" type="search" placeholder="搜索会话标题或知识库" v-model="search"
             aria-label="搜索会话标题或知识库" @keydown.enter.prevent="e => !e.isComposing && choose(filtered[0])" />
      <button class="icon-btn" aria-label="关闭搜索" @click="finder.close()"><X /></button>
    </div>
    <div class="finder-list">
      <p v-if="!filtered.length" class="hint">{{ history.length ? '没有找到匹配的会话' : '暂无会话记录' }}</p>
      <SessionRow v-for="s in filtered" :key="s.id" :item="s" :library="library(s.kb_id)"
                  :current="sid===s.id" :busy="busy" @open="choose" @delete="emit('delete',s)">
        <small>{{ library(s.kb_id) }}</small>
      </SessionRow>
    </div>
  </dialog>
</template>
