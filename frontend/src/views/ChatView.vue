<script setup>
import { ref, computed, nextTick, watch, onMounted, onUnmounted } from 'vue'
import { get, ask, put, remove } from '../api.js'
import { profile } from '../auth.js'

import { ChartNoAxesColumn, PanelLeft, Settings2, X, Monitor, Printer } from 'lucide-vue-next'
import PassageDialog from '../components/PassageDialog.vue'
import WorkspaceSide from '../components/WorkspaceSide.vue'
import WelcomePanel from '../components/WelcomePanel.vue'
import MessageTurn from '../components/MessageTurn.vue'
import QueryComposer from '../components/QueryComposer.vue'
import ThemeToggle from '../components/ThemeToggle.vue'

const dialog = ref()
const present = ref(false)
let draft=null
function edit(text){
  if (busy.value || (input.value && !confirm('替换当前输入的草稿？'))) return
  input.value=text
  nextTick(()=>composer.value?.focus())
}
function printChat(){window.print()}
function keys(e){if(e.key==='Escape') present.value=false}
onMounted(()=>window.addEventListener('keydown',keys))
onUnmounted(()=>window.removeEventListener('keydown',keys))
const labels = {answered:'已回答', refused:'依据不足', timeout:'请求超时', interrupted:'已中断',
  unavailable:'暂不可用', budget:'达到处理上限'}
const props = defineProps({ active: Boolean })
const emit = defineEmits(['admin', 'logout'])
const checking = ref(true)
const bases = ref([]), kb = ref(''), history = ref([]), sid = ref(null)
const input = ref(''), rows = ref([]), busy = ref(false), error = ref('')
const feed = ref(), side = ref(false), health = ref(null)

const collapsed = ref(localStorage.getItem('qa.collapsed') === 'yes')
const composer = ref()
const currentTitle = computed(() => history.value.find(s=>s.id===sid.value)?.title || rows.value[0]?.question || '新会话')

function toggleSide() {
  if (window.matchMedia('(max-width: 720px)').matches) {
    side.value = !side.value
    return
  }
  collapsed.value = !collapsed.value
  localStorage.setItem('qa.collapsed', collapsed.value ? 'yes' : 'no')
}
function selectBase(id) {
  if (busy.value) return
  side.value = false
  if (id === kb.value) return
  kb.value = id
  reset()
}
const preferenceKey = computed(() => profile.value?.id == null ? '' :
  'qa.mode.' + JSON.stringify([profile.value.tenant_id,profile.value.id,profile.value.username]))
const preference = ref('deepseek')
watch(preferenceKey, key => {
  preference.value = key && localStorage.getItem(key) === 'extract' ? 'extract' : 'deepseek'
}, { immediate: true })
const restricted = computed(() => bases.value.find(b => b.id === kb.value)?.local_only === true)
const canUseDeepSeek = computed(() => !!health.value?.deepseek_available && !restricted.value)
const mode = computed(() => health.value?.generation === 'qwen' ? 'qwen'
  : canUseDeepSeek.value ? preference.value : 'extract')
function chooseMode(value) {
  if (busy.value || (value === 'deepseek' && !canUseDeepSeek.value)) return
  preference.value = value
  if (preferenceKey.value) localStorage.setItem(preferenceKey.value, value)
  error.value = ''
  nextTick(() => composer.value?.focus())
}
const ready = computed(() => bases.value.length > 0)
const samples = computed(() => kb.value === 'hr' || kb.value === '207' ? [
  '年休假需要提前几天申请？','请两天假需要谁审批？','我们年假多少天？','研发岗位试用期工资是多少？', ...(health.value?.agentic ? ['婚假有多少天？研发岗位试用期工资是多少？','病假需要哪些材料？申请病假要提前几天？'] : [])
] : (kb.value==='enterprise' || bases.value.some(b=>b.id===kb.value && b.name==='企业实训资料')) ? [
  'ERR-3011 的触发条件是什么？','NET 慢闪是什么意思？',
  '普通员工去北京住5晚，每晚600元，超标吗？','ERR-5021 怎么处理？整机质保多久？'
] : kb.value==='fixture' ? ['试用期员工如何申请年假？','年休假要提前几天申请？'] : [])
const usage = ref(null)
const stats = ref()
async function showUsage() {
  usage.value = null
  stats.value.showModal()
  try { usage.value = await get('agent/usage') }
  catch(e) { stats.value?.close(); await handleError(e) }
}
const steps = {plan:'规划任务',assess:'判断证据',rewrite:'理解问题',retrieve:'检索资料',rerank:'筛选条款',generate:'整理答复',verify:'核对原文',fallback:'检查可答范围'}
const scroll = () => nextTick(() => { if (feed.value) feed.value.scrollTop = feed.value.scrollHeight })

async function allSessions() {
  const list = []
  for (let page = 1; ; page++) {
    const block = await get('sessions?size=100&page=' + page)
    list.push(...block)
    if (block.length < 100) return list
  }
}
async function refresh() { history.value = await allSessions() }
// Only remember identifiers. Recheck access before reading anything back.
let firstLoad = true, sourceVersion = 0
function remember() {
  sessionStorage.setItem('qa.current', JSON.stringify({user:profile.value?.id, kb:kb.value, sid:sid.value}))
}
function savedView() {
  try { return JSON.parse(sessionStorage.getItem('qa.current')) } catch { return null }
}
function reset() {
  if (!busy.value) {
    resetView()
    remember()
    nextTick(() => composer.value?.focus())
  }
}
function resetView() {
  sourceVersion++
  rows.value = []; sid.value = null; input.value = ''; error.value = ''; side.value = false
}
const deleteDialog = ref(), target = ref(null), deleteError = ref('')
function requestDelete(item) {
  if (busy.value) return
  target.value = item
  deleteError.value = ''
  nextTick(() => deleteDialog.value?.showModal())
}
function cancelDelete() {
  if (busy.value) return
  deleteDialog.value?.close()
  target.value = null
}
async function confirmDelete() {
  if (!target.value || busy.value) return
  const id = target.value.id
  deleteError.value = ''
  busy.value = true
  try {
    await remove('sessions/' + encodeURIComponent(id))
    revision++ // Ignore a session list requested before this deletion.
    history.value = history.value.filter(s => s.id !== id)
    if (sid.value === id) {
      resetView()
      remember()
      nextTick(() => composer.value?.focus())
    }
  } catch (e) {
    if (e.status === 401 || e.name === 'AbortError') return
    if (e.status === 404) await loadAccess()
    if (e.status !== 404 || !bases.value.length || history.value.some(s => s.id === id)) {
      deleteError.value = '删除失败，' + (e.status === 405 ? '请重启后端服务后重试。' : '请稍后重试。')
      return
    }
  } finally {
    busy.value = false
  }
  cancelDelete()
}

async function open(item) {
  if (busy.value) return
  resetView(); busy.value = true
  const version = revision
  try {
    const turns = []
    for (let page=1;;page++) {
      const block = await get('sessions/' + item.id + '/messages?page=' + page)
      if (version !== revision) return
      turns.push(...block)
      if (block.length < 50) break
    }
    kb.value = item.kb_id; sid.value = item.id; rows.value = turns; remember(); scroll()
  } catch(e) { await handleError(e) } finally { busy.value=false }
}
async function submit(q) {
  if (busy.value) return
  if (!ready.value) { error.value = '当前账号还没有可用知识库，请让管理员在「账号与授权」里授予'; return }
  const question = q.trim()
  if (!question) { error.value = '请填写问题后再发送'; return }
  error.value=''; busy.value=true; input.value=''
  rows.value.push({question, result:{answer:'', citations:[]}, progress:'正在提交'})
  const turn=rows.value.at(-1)
  scroll()
  try {
    await ask({kb_id:kb.value, question, session_id:sid.value, mode:mode.value==='qwen' ? undefined : mode.value}, (kind, payload) => {
      if (rows.value.at(-1) !== turn) return
      if (kind==='progress') {
        if (payload.detail) (turn.live ??= []).push(payload)
        turn.progress=steps[payload.node] || '处理中'
        sid.value=payload.session_id
        remember()
      }
      if (kind==='delta') { turn.progress=''; turn.result.answer+=payload.text }
      if (kind==='done') { turn.result=payload; sid.value=payload.session_id; turn.progress=''; remember() }
      scroll()
    })
    if (rows.value.at(-1) === turn) await refresh()
  } catch(e) {
    turn.progress=''
    if (!turn.result.status) {
      if (!input.value && !e.status && rows.value.includes(turn)) input.value=question
      turn.result = {status:'interrupted', answer:'本轮已中断，请重试。', citations:[]}
      if (sid.value && !e.status && e.name !== 'AbortError') {
        try { await refresh() } catch (refreshError) { await handleError(refreshError) }
      }
    }
    await handleError(e)
  } finally { busy.value=false }
}
async function rate(turn, rating) {
  if (turn.saving || !rating) return
  turn.saving = true
  try {
    await put('requests/' + turn.result.request_id + '/feedback', { rating, comment:turn.comment || '' })
    turn.rating = rating
    turn.editing = false
    turn.notice = '评价已保存'
  } catch (e) { await handleError(e) }
  finally { turn.saving = false }
}
async function source(turn,index,locate=false) {
  const version = ++sourceVersion
  if (!locate && turn.show===index) { turn.show=null; return }
  turn.show=null
  error.value=''
  try {
    const data=await get('citations/'+turn.result.request_id+'/'+(index+1)+(locate?'?context=true':''))
    if (version!==sourceVersion || !props.active || data.kb_id!==kb.value) return
    turn.source=data
    turn.show=index
    if (locate) {
      if (!data.location?.trim() || !data.chunk_id) {error.value='缺少位置信息，无法定位';return}
      await dialog.value?.open(data)
    } else {
      await nextTick()
      document.getElementById('cite-'+turn.result.request_id)?.scrollIntoView({block:'nearest'})
    }
  } catch(e) { if(version===sourceVersion) await handleError(e) }
}
async function handleError(e) {
  if (e.status === 401 || e.name === 'AbortError') return
  if ([403, 404].includes(e.status)) await loadAccess(!busy.value)
  error.value = e instanceof TypeError || e.message==='Failed to fetch' ? '网络连接中断，请恢复连接后重试。' : e.message
}

// 权限由后端决定。管理页返回、切回本标签页或请求被拒后重新确认。
let revision = 0
async function loadAccess(restore=false) {
  const version = ++revision
  const previousId = sid.value
  try {
    const [info, allowed, sessions] = await Promise.all([
      get('health'), get('knowledge-bases'), allSessions()
    ])
    if (version !== revision) return
    health.value = info
    bases.value = allowed
    history.value = sessions.filter(s => allowed.some(b => b.id === s.kb_id))
    if (!allowed.some(b => b.id === kb.value)) {
      resetView()
      kb.value = allowed[0]?.id || ''
    } else if (previousId && previousId === sid.value && !history.value.some(s => s.id === previousId)) {
      resetView()
    }
    error.value = ''
    const saved = savedView()
    if (firstLoad || restore || draft) {
      firstLoad = false
      if (saved && saved.user === profile.value?.id && allowed.some(b=>b.id===saved.kb)) {
        kb.value = saved.kb
        const item = history.value.find(s=>s.id===saved.sid && s.kb_id===saved.kb)
        if (item) await open(item)
        else if (saved.sid) resetView()
      }
    }
    if (version===revision) {
      if(draft && draft.owner===preferenceKey.value && draft.kb===kb.value && draft.sid===sid.value && !input.value) input.value=draft.text
      draft=null
      remember()
    }
  } catch (e) {
    if (version !== revision || e.name === 'AbortError' || e.status === 401) return
    if(!e.status && input.value && kb.value) draft={text:input.value,kb:kb.value,sid:sid.value,owner:preferenceKey.value}
    if(e.status) draft=null
    bases.value = []; history.value = []; kb.value = ''
    resetView()
    error.value = '无法刷新授权，请检查连接后重试'
  } finally {
    if (version === revision) {
      const restored = checking.value
      checking.value = false
      if (restored) scroll()
    }
  }
}

watch(() => props.active, active => {
  checking.value = true
  if (active) loadAccess(true)
  else { revision++; sourceVersion++ }
}, { immediate: true })

function onFocus() {
  if (props.active && !checking.value && !busy.value) loadAccess()
}
onMounted(() => window.addEventListener('focus', onFocus))
onUnmounted(() => {
  revision++
  window.removeEventListener('focus', onFocus)
})
</script>

<template>
  <p v-if="active && checking" class="loading" role="status">正在核对知识库权限…</p>
  <div class="shell" :class="{ collapsed:collapsed||present, present }" v-else-if="active">
    <WorkspaceSide :bases="bases" :kb="kb" :history="history" :sid="sid" :side="side" :busy="busy"
      @reset="reset" @select="selectBase" @toggle="toggleSide" @close="side=false" @open="open" @delete="requestDelete"
      @logout="emit('logout')" @admin="emit('admin',kb)"/>
    <dialog ref="deleteDialog" class="delete-dialog" aria-labelledby="delete-title" aria-describedby="delete-details"
            @cancel.prevent="cancelDelete" @click.self="cancelDelete">
      <div class="dialog-body">
        <h3 id="delete-title">删除会话？</h3>
        <p id="delete-details">将永久删除「<strong>{{ target?.title }}</strong>」中的全部问答和反馈。此操作无法撤销。</p>
        <div v-if="deleteError" role="alert">{{ deleteError }}</div>
        <div class="delete-actions">
          <button autofocus :disabled="busy" @click="cancelDelete">取消</button>
          <button class="confirm-delete" :disabled="busy" @click="confirmDelete">{{ busy ? '正在删除…' : '删除' }}</button>
        </div>
      </div>
    </dialog>
    <main class="workspace" :class="{empty:!rows.length}">
      <dialog class="agent-stats" ref="stats" aria-label="模型用量" @click.self="stats.close()">
        <div class="dialog-body">
          <div class="dialog-title"><h3>我的用量</h3><button class="icon-btn" aria-label="关闭" @click="stats.close()"><X/></button></div>
          <p>统计当前有权访问的最近 100 条已保存问答。</p>
          <dl v-if="usage">
            <div v-for="(item,k) in {'questions':'问答次数','calls':'生成与校验请求','tokens':'已结算 Token','avg_ms':'平均耗时（毫秒）','failures':'服务或预算异常'}" :key="k">
              <dt>{{item}}</dt><dd>{{usage[k]}}</dd>
            </div>
          </dl>
          <p v-else>正在统计…</p>
        </div>
      </dialog>
      <PassageDialog ref="dialog" :key="kb" />
      <header class="topbar">
        <button class="icon-btn menu" @click="toggleSide" aria-label="打开会话列表" title="展开侧栏"><PanelLeft /></button>
        <strong class="truncate">{{ currentTitle }}</strong>
        <div class="top-actions">
          <button class="usage-btn" v-if="health?.agentic" @click="showUsage" title="我的用量" aria-label="我的用量">
            <ChartNoAxesColumn :size="17" /><span>用量</span>
          </button>
          <button class="icon-btn" aria-label="展示模式" :aria-pressed="present" title="展示模式 · Esc 退出" @click="present=!present"><Monitor :size="18"/></button>
          <button v-if="rows.length" class="icon-btn" aria-label="打印会话" :disabled="busy" title="打印或保存为 PDF" @click="printChat"><Printer :size="18"/></button>
          <ThemeToggle />
          <button class="icon-btn act" title="账号与授权" aria-label="账号与授权" :disabled="busy" @click="emit('admin',kb)"><Settings2 /></button>
        </div>
      </header>
      <section class="feed" v-show="rows.length" ref="feed" aria-label="对话记录">
        <MessageTurn v-for="(turn,i) in rows" :key="i" :turn="turn" :steps="steps" :labels="labels"
          @edit="edit" :latest="i===rows.length-1" @rate="rate" @source="source" :busy="busy" :current-mode="mode" @offline="chooseMode('extract')" />
      </section>
      <WelcomePanel :empty="!rows.length" :kb="kb" :ready="ready" :samples="samples" :busy="busy"
        @ask="submit" @refresh="loadAccess()">
        <QueryComposer ref="composer" v-model="input" :bases="bases" :kb="kb" :busy="busy" :health="health"
          :mode="mode" :online="canUseDeepSeek" @mode="chooseMode"
          :error="error" @select="selectBase" @send="submit" @dismiss="error=''" />
      </WelcomePanel>
    </main>
  </div>
</template>
