<script setup>
import { ArrowLeft } from 'lucide-vue-next'
import ThemeToggle from '../components/ThemeToggle.vue'
import DocumentManager from '../components/DocumentManager.vue'
import KnowledgeBaseManager from '../components/KnowledgeBaseManager.vue'
import { ref, onMounted } from 'vue'
import { get, put, remove, patch } from '../api.js'
import { token, profile, DEMO } from '../auth.js'

const props = defineProps({initialKb:String})
const me = ref(null)
const demo = token.value === DEMO.username
const bases = ref([]), kb = ref(props.initialKb || 'hr'), target = ref(''), permission = ref('read')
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
    if (!demo && fresh.role === 'admin') await listUsers(page.value)
    if (bases.value.length && !bases.value.some(b => b.id === kb.value)) kb.value = bases.value[0].id
    error.value = ''
  } catch (e) {
    if (e.status !== 401) error.value = e.message
  }
}

async function grant() { await change('grant') }
async function revoke() { await change('revoke') }

async function change(kind) {
  if (busy.value) return
  notice.value = ''
  error.value = ''
  const id = target.value.trim(), kbId = kb.value.trim()
  if (!kbId) { error.value = '请填写已启用的知识库编号'; return }
  if (!/^(?:[1-9]\d{0,9}|[a-f0-9]{32})$/.test(id)) { error.value = '请填写目标账号的数字 ID 或 32 位十六进制 ID'; return }
  const name = (bases.value.find(b => b.id === kbId) || {}).name || kbId
  busy.value = true
  try {
    if (kind === 'grant') {
      await put('knowledge-bases/' + encodeURIComponent(kbId) + '/members/' + id, { permission: permission.value })
      notice.value = '已授予 ' + id + ' 对「' + name + '」的 ' + permission.value + ' 权限'
    } else {
      await remove('knowledge-bases/' + encodeURIComponent(kbId) + '/members/' + id)
      notice.value = '已撤销 ' + id + ' 在「' + name + '」上的权限'
    }
    await load()
  } catch (e) {
    if (e.status === 403) error.value = '需要管理员角色或该库的 manage 权限'
    else if (e.status === 404) error.value = '用户或知识库不存在，核对 id 后重试'
    else if (e.status !== 401) error.value = e.message
  } finally { busy.value = false }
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
      <p>管理账号、角色和知识库授权。文档操作使用授权栏中的知识库编号。</p>
    </header>

    <section class="panel">
      <h2>我的账号</h2>
      <dl>
        <dt>用户名</dt><dd>{{ me?.username || '—' }}</dd>
        <dt>角色</dt><dd>{{ me?.role === 'admin' ? '管理员' : me?.role === 'demo' ? '演示身份' : '员工' }}</dd>
        <dt>账号 ID</dt>
        <dd class="id">{{ me?.id || '—' }} <button class="link" type="button" @click="copy">复制</button></dd>
        <dt>可用知识库</dt>
        <dd>{{ me?.kb_ids?.length ? me.kb_ids.join('、') : '暂无，需管理员授权' }}</dd>
      </dl>
      <p v-if="notice" class="ok" role="status">{{ notice }}</p>
    </section>

    <section v-if="!demo && me?.role === 'admin'" class="panel">
      <h2>账号角色 · {{ total }} 人</h2>
      <p class="tip">管理员可以调整本租户的角色。知识库阅读权限需单独授予。</p>
      <div v-for="u in members" :key="u.id" class="acts">
        <strong style="overflow-wrap:anywhere">{{ u.username }}{{ u.id === me.id ? '（我）' : '' }}</strong>
        <span>{{ u.role === 'admin' ? '管理员' : '员工' }}</span>
        <button class="ghost" :disabled="busy" @click="manage(page, u)">
          {{ u.role === 'admin' ? '设为员工' : '设为管理员' }}
        </button>
        <button class="ghost" :disabled="busy" @click="target = u.id">填入授权栏</button>
      </div>
      <div v-if="total > pageSize" class="acts">
        <button :disabled="busy || page === 1" @click="manage(page - 1)">上一页</button>
        <span>{{ page }} / {{ Math.ceil(total / pageSize) }}</span>
        <button :disabled="busy || page * pageSize >= total" @click="manage(page + 1)">下一页</button>
      </div>
    </section>
    <p v-if="roleNotice" class="ok" role="status">{{ roleNotice }}</p>

    <KnowledgeBaseManager v-if="!demo && me?.role === 'admin'" @changed="load" @select="kb = $event" />

    <section v-if="me && !demo" class="panel">
      <h2>成员授权</h2>
      <p class="tip">管理员或被授予 manage 的成员可操作。授权范围限同一租户的内置库和自建库。</p>
      <div class="row">
        <label>知识库编号
          <input v-model="kb" list="kb-ids" :disabled="busy" placeholder="选择或输入知识库编号" maxlength="80" />
          <datalist id="kb-ids">
            <option v-for="b in bases" :key="b.id" :value="b.id">{{ b.name }}</option>
          </datalist>
        </label>
        <label>权限
          <select v-model="permission" :disabled="busy">
            <option value="read">read · 可查询</option>
            <option value="manage">manage · 可查询并管成员</option>
          </select>
        </label>
      </div>
      <p class="tip">列表只显示已授权的库，也可以手动填写知识库编号。</p>
      <label>目标账号 ID
        <input v-model="target" :disabled="busy" placeholder="请输入对方在「我的账号」中复制的 ID" maxlength="32" />
      </label>
      <div class="acts">
        <button type="button" :disabled="busy" @click="grant">{{ busy ? '提交中' : '授予' }}</button>
        <button type="button" class="ghost" :disabled="busy" @click="revoke">撤销该库权限</button>
      </div>
      <p class="tip">撤权后，后续请求会重新校验权限，正在生成的答复也会在推送期间复核权限。</p>
    </section>

    <DocumentManager v-if="me && !demo" :kb="kb.trim()" />
    <p role="alert" v-if="error">{{ error }}</p>
  </main>
</template>
