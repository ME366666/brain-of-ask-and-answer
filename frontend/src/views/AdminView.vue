<script setup>
import { ArrowLeft } from 'lucide-vue-next'
import ThemeToggle from '../components/ThemeToggle.vue'
import DocumentManager from '../components/DocumentManager.vue'
import KnowledgeBaseManager from '../components/KnowledgeBaseManager.vue'
import MemberAccessDialog from '../components/MemberAccessDialog.vue'
import { ref, onMounted } from 'vue'
import { get, patch } from '../api.js'
import { token, profile, DEMO } from '../auth.js'

const props = defineProps({initialKb:String})
const me = ref(null)
const demo = token.value === DEMO.username
const bases = ref([]), libraries = ref([]), documents = ref(null), access = ref(null)
const permissionNotice = ref('')
const notice = ref(''), error = ref(''), busy = ref(false)

async function load() {
  try {
    // 每次进页面重新取一次，撤权或换角色后立刻能看到当前授权库。
    const current = token.value
    const fresh = demo ? DEMO : await get('auth/me')
    const allowed = await get('knowledge-bases')
    if (current !== token.value) return
    me.value = fresh
    profile.value = fresh
    bases.value = allowed
    const catalog = new Map(allowed.map(item => [item.id, item]))
    if (!demo && fresh.role === 'admin') {
      const managed = await get('knowledge-bases/managed')
      if (current !== token.value) return
      for (const item of managed) catalog.set(item.id, { ...item, editable: true })
    }
    libraries.value = [...catalog.values()]
    if (fresh.role === 'admin') await listUsers(page.value)
    error.value = ''
  } catch (e) {
    if (e.status !== 401) error.value = e.message
  }
}

function showDocuments(library, created = false) {
  documents.value = { library, created }
}
function grantAccess(selection) {
  permissionNotice.value = ''
  access.value = selection
}
function accessChanged(message) {
  access.value = null
  permissionNotice.value = message
  load()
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

onMounted(load)
</script>

<template>
  <main class="admin">
    <header>
      <div class="admin-tools">
        <a class="back" href="#/"><ArrowLeft :size="16"/>回到问答</a>
        <ThemeToggle/>
      </div>
      <h1>账号与授权</h1>
    </header>
    <p role="alert" v-if="error">{{ error }}</p>
    <p v-if="permissionNotice" class="ok" role="status">{{ permissionNotice }}</p>
    <KnowledgeBaseManager v-if="me && !demo" :libraries="libraries" :admin="me.role === 'admin'"
      :initial-kb="props.initialKb" @changed="load" @documents="showDocuments" @access="grantAccess({library: $event})" />
    <DocumentManager v-if="documents" v-bind="documents" @close="documents = null" />
    <MemberAccessDialog v-if="access" v-bind="access" :libraries="libraries" :users="members" :me="me"
      @changed="accessChanged" @close="access = null" />

    <section class="panel">
      <h2>我的账号</h2>
      <dl>
        <dt>用户名</dt><dd>{{ me?.username || '—' }}</dd>
        <dt>角色</dt><dd>{{ me?.role === 'admin' ? '管理员' : me?.role === 'demo' ? '演示身份' : '员工' }}</dd>
        <dt>账号 ID</dt>
        <dd class="id">{{ me?.id || '—' }} <button class="link" type="button" @click="copy">复制</button></dd>
        <dt>可用知识库</dt>
        <dd>{{ bases.length ? bases.map(b => b.name).join('、') : '暂无，需管理员授权' }}</dd>
      </dl>
      <p v-if="notice" class="ok" role="status">{{ notice }}</p>
    </section>

    <section v-if="!demo && me?.role === 'admin'" class="panel">
      <h2>账号角色 · {{ total }} 人</h2>
      <p class="tip">角色决定谁能管理账号。点击「分配知识库」选择这个人可以使用的资料。</p>
      <div v-for="u in members" :key="u.id" class="acts">
        <strong style="overflow-wrap:anywhere">{{ u.username }}{{ u.id === me.id ? '（我）' : '' }}</strong>
        <span>{{ u.role === 'admin' ? '管理员' : '员工' }}</span>
        <button class="ghost" :disabled="busy" @click="manage(page, u)">
          {{ u.role === 'admin' ? '设为员工' : '设为管理员' }}
        </button>
        <button class="ghost" :disabled="busy" @click="grantAccess({user: u})">分配知识库</button>
      </div>
      <div v-if="total > pageSize" class="acts">
        <button :disabled="busy || page === 1" @click="manage(page - 1)">上一页</button>
        <span>{{ page }} / {{ Math.ceil(total / pageSize) }}</span>
        <button :disabled="busy || page * pageSize >= total" @click="manage(page + 1)">下一页</button>
      </div>
    </section>
    <p v-if="roleNotice" class="ok" role="status">{{ roleNotice }}</p>
  </main>
</template>
