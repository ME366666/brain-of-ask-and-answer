<script setup>
import { ArrowLeft } from 'lucide-vue-next'
import ThemeToggle from '../components/ThemeToggle.vue'
import DocumentManager from '../components/DocumentManager.vue'
import KnowledgeBaseManager from '../components/KnowledgeBaseManager.vue'
import { ref, computed, onMounted, onUnmounted } from 'vue'
import { get, patch } from '../api.js'
import { token, profile, DEMO } from '../auth.js'

const me = ref(null)
const demo = token.value === DEMO.username
const isAdmin = computed(() => !demo && me.value?.role === 'admin')
const libraries = ref([]), documents = ref(null)
const notice = ref(''), error = ref(''), busy = ref(false)

function clearManagement() {
  libraries.value = []
  members.value = []
  documents.value = null
  roleNotice.value = ''
}

let revision = 0
async function load() {
  const version = ++revision
  try {
    const fresh = demo ? DEMO : await get('auth/me')
    if (version !== revision) return
    me.value = profile.value = fresh
    error.value = ''
    if (!isAdmin.value) {
      clearManagement()
      return
    }
    const [allowed, managed] = await Promise.all([get('knowledge-bases'), get('knowledge-bases/managed')])
    if (version !== revision) return
    const catalog = new Map(allowed.map(item => [item.id, item]))
    for (const item of managed) catalog.set(item.id, { ...item, editable: true })
    libraries.value = [...catalog.values()]
    await listUsers(page.value)
  } catch (e) {
    if (version !== revision) return
    me.value = null
    clearManagement()
    if (e.status !== 401) error.value = e.message
  }
}

function showDocuments(library, created = false) {
  documents.value = { library, created }
}
async function copy() {
  try {
    await navigator.clipboard.writeText(me.value?.id || '')
    notice.value = '账号 ID 已复制'
  } catch { error.value = '浏览器不允许自动复制，请手动选中复制' }
}

const members = ref([]), page = ref(1), total = ref(0), roleNotice = ref('')
const pageSize = 10

async function listUsers(next) {
  const data = await get('users?page=' + next + '&size=' + pageSize)
  if (!isAdmin.value) return
  members.value = data.items
  total.value = data.total
  page.value = next
}

async function manage(next, user = null) {
  if (busy.value) return
  busy.value = true
  error.value = roleNotice.value = ''
  try {
    if (user) {
      const role = user.role === 'admin' ? 'employee' : 'admin'
      const label = role === 'admin' ? '管理员' : '员工'
      if (!window.confirm('确认将 ' + user.username + ' 设为' + label + '？')) return
      await patch('users/' + user.id + '/role', { role })
      roleNotice.value = user.username + ' 已设为' + label
      if (user.id === me.value.id) {
        members.value = []
        await load()
        return
      }
    }
    await listUsers(next)
  } catch (e) {
    if (e.status === 403) { members.value = []; await load() }
    if (e.status !== 401) error.value = e.message
  } finally { busy.value = false }
}

onMounted(() => {
  load()
  window.addEventListener('focus', load)
})
onUnmounted(() => {
  revision++
  window.removeEventListener('focus', load)
})
</script>

<template>
  <main class="admin">
    <header>
      <div class="admin-tools">
        <a class="back" href="#/"><ArrowLeft :size="16"/>回到问答</a>
        <ThemeToggle/>
      </div>
      <h1>设置</h1>
    </header>
    <p role="alert" v-if="error">{{ error }}</p>
    <template v-if="isAdmin">
      <KnowledgeBaseManager :libraries="libraries" @changed="load"
        @documents="showDocuments" />
      <DocumentManager v-if="documents" v-bind="documents" @close="documents = null" />
    </template>

    <section class="panel">
      <h2>我的账号</h2>
      <dl>
        <dt>用户名</dt><dd>{{ me?.username || '—' }}</dd>
        <dt>角色</dt><dd>{{ me?.role === 'admin' ? '管理员' : me?.role === 'demo' ? '演示身份' : '员工' }}</dd>
        <dt>账号 ID</dt>
        <dd class="id">{{ me?.id || '—' }} <button class="link" type="button" @click="copy">复制</button></dd>
      </dl>
      <p v-if="notice" class="ok" role="status">{{ notice }}</p>
    </section>

    <section v-if="isAdmin" class="panel">
      <h2>账号角色 · {{ total }} 人</h2>
      <p class="tip">全员都可以提问。管理员还可以管理知识库、文档和账号角色。</p>
      <div v-for="u in members" :key="u.id" class="acts">
        <strong style="overflow-wrap:anywhere">{{ u.username }}{{ u.id === me.id ? '（我）' : '' }}</strong>
        <span class="account-number">ID {{ u.id }}</span>
        <span>{{ u.role === 'admin' ? '管理员' : '员工' }}</span>
        <button class="ghost" :disabled="busy" @click="manage(page, u)">
          {{ u.role === 'admin' ? '设为员工' : '设为管理员' }}
        </button>
      </div>
      <div v-if="total > pageSize" class="acts">
        <button :disabled="busy || page === 1" @click="manage(page - 1)">上一页</button>
        <span>{{ page }} / {{ Math.ceil(total / pageSize) }}</span>
        <button :disabled="busy || page * pageSize >= total" @click="manage(page + 1)">下一页</button>
      </div>
    </section>
    <p v-if="isAdmin && roleNotice" class="ok" role="status">{{ roleNotice }}</p>
  </main>
</template>
