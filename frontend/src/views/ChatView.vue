<script setup>
import { ref, computed, nextTick, watch, onMounted, onUnmounted } from 'vue'
import { get, ask, put } from '../api.js'
import { profile } from '../auth.js'

import PassageDialog from '../components/PassageDialog.vue'

const dialog = ref()
const labels = {answered:'已回答', refused:'依据不足', timeout:'请求超时', interrupted:'已中断',
  unavailable:'暂不可用', budget:'达到处理上限'}
const props = defineProps({ active: Boolean })
const emit = defineEmits(['admin', 'logout'])
const checking = ref(true)
const bases = ref([]), kb = ref(''), history = ref([]), sid = ref(null)
const input = ref(''), rows = ref([]), busy = ref(false), error = ref('')
const feed = ref(), side = ref(false), health = ref(null)

const ready = computed(() => bases.value.length > 0)
const samples = computed(() => kb.value === 'hr' || kb.value === '207' ? [
  '年休假需要提前几天申请？','请两天假需要谁审批？','漏打卡怎么补卡？','研发岗位试用期工资是多少？', ...(health.value?.agentic ? ['婚假有多少天？研发岗位试用期工资是多少？','病假需要哪些材料？申请病假要提前几天？'] : [])
] : kb.value==='enterprise' ? [
  'ERR-3011 的触发条件是什么？','NET 慢闪是什么意思？',
  '普通员工去北京出差住宿上限是多少？','ERR-5021 怎么处理？整机质保多久？'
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
  if (!busy.value) { resetView(); remember() }
}
function resetView() {
  sourceVersion++
  rows.value = []; sid.value = null; input.value = ''; error.value = ''; side.value = false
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
    await ask({kb_id:kb.value, question, session_id:sid.value}, (kind, payload) => {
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
function parts(result) {
  if (!result.citations.length) return [{text:result.answer}]
  return result.answer.split(/(\[\d+\])/).map((text, i) => {
    const index = Number(text.slice(1,-1))-1
    return i%2 && result.citations[index] ? {text,index} : {text}
  })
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
  error.value = e.message
}

// 权限由后端决定。管理页返回、切回本标签页或请求被拒后重新确认。
let revision = 0
async function loadAccess(restore=false) {
  const version = ++revision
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
    }
    error.value = ''
    const saved = savedView()
    if (firstLoad || restore) {
      firstLoad = false
      if (saved && saved.user === profile.value?.id && allowed.some(b=>b.id===saved.kb)) {
        kb.value = saved.kb
        const item = history.value.find(s=>s.id===saved.sid && s.kb_id===saved.kb)
        if (item) await open(item)
        else if (saved.sid) resetView()
      }
    }
    if (version===revision) remember()
  } catch (e) {
    if (version !== revision || e.name === 'AbortError' || e.status === 401) return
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
  <p v-if="active && checking" role="status">正在核对知识库权限…</p>
  <div class="shell" v-else-if="active">
    <aside :class="{visible:side}">
      <div class="brand"><b>知</b> 问答大脑</div>
      <button class="new" :disabled="busy" @click="reset">＋　新建会话</button>
      <h4>最近会话</h4>
      <nav>
        <p v-if="!history.length">还没有会话记录</p>
        <button v-for="s in history" :key="s.id" :class="{active:sid===s.id}" :disabled="busy" @click="open(s)">{{s.title}}</button>
      </nav>
      <small class="me">
        <span>{{profile?.username || '未登录'}}{{profile?.role==='admin' ? ' · 管理员' : profile?.role==='demo' ? ' · 演示身份' : ''}}</span>
        <button type="button" class="link" :disabled="busy" @click="emit('admin',kb)">账号与授权</button>
        <button type="button" class="link" @click="emit('logout')">退出</button>
      </small>
    </aside>
    <button class="veil" v-if="side" aria-label="关闭会话列表" @click="side=false"></button>
    <main>
      <dialog class="agent-stats" ref="stats" aria-label="模型用量">
        <h3>我的模型用量</h3>
        <p>当前可访问会话中最近 100 条问答，仅统计 V1.2 已保存记录。</p>
        <dl v-if="usage">
          <div v-for="(item,k) in {'questions':'问答次数','calls':'生成与校验请求','tokens':'已结算 Token','avg_ms':'平均耗时（毫秒）','failures':'服务或预算异常'}" :key="k">
            <dt>{{item}}</dt><dd>{{usage[k]}}</dd>
          </div>
        </dl>
        <p v-else>正在统计…</p>
        <button @click="stats.close()">关闭</button>
      </dialog>
      <PassageDialog ref="dialog"  :key="kb"/>
      <header>
        <button class="menu" @click="side=true" aria-label="打开会话列表">☰</button>
        <select v-if="ready" v-model="kb" :disabled="busy" @change="reset" aria-label="选择知识库">
          <option v-for="b in bases" :key="b.id" :value="b.id">{{b.name}}</option>
        </select>
        <span v-else>未获授权知识库</span>
        <span class="state">{{health ? (health.search==='course' ? (health.embedding==='bm25-only' ? '课程库 · BM25' : '课程库 · 混合检索') : health.search==='http' ? '接口联调' : health.search==='mock' ? '固定样本' : '本地检索') : '连接中'}} · {{health?.model || '原文摘录'}}</span>
        <button class="usage-btn" v-if="health?.agentic" @click="showUsage">用量</button>
        <button class="act" :disabled="busy" @click="emit('admin',kb)">账号</button>
        <button class="act" @click="emit('logout')">退出</button>
      </header>
      <section ref="feed">
        <div class="welcome" v-if="!rows.length">
          <div class="mark">§</div>
          <div class="agent-label" v-if="health?.agentic">V1.2 · Agentic RAG</div>
          <h1>想查哪条制度？</h1>
          <p v-if="!ready">当前账号还没有知识库权限，先到「账号与授权」查看自己的授权状态，或请管理员授权后再提问。</p>
          <button v-if="!ready" class="link" @click="loadAccess()">刷新权限</button>
          <p v-else-if="kb==='hr'">从员工手册和考勤办法中查找条款，点开出处即可核对原文。</p>
          <p v-else-if="kb==='enterprise'">可查询故障代码、指示灯、现场安装、售后质保和差旅报销。点击引用可核对工作表行号、页码或原文段落。</p>
          <p v-else-if="kb==='fixture'">这里仅收录申请步骤，可用于测试资料不足时的答复。</p>
          <p v-else>输入问题，在当前授权库内查找资料。</p>
          <div class="examples" v-if="ready">
            <button v-for="q in samples" :key="q" :disabled="busy" @click="submit(q)">{{q}} <span>↗</span></button>
          </div>
        </div>
        <article v-for="(turn,i) in rows" :key="turn.result.request_id || i">
          <div class="question">{{turn.question}}</div>
          <h3>问答大脑 <small role="status">{{turn.progress || (turn.result.agent?.outcome==='clarify' ? '需要澄清' : turn.result.agent?.outcome==='partial' ? '部分回答' : labels[turn.result.status])}}</small></h3>
          <details class="agent-log" v-if="turn.result.agent || turn.live?.length" :open="!!turn.progress">
            <summary>智能体执行过程
              <small v-if="turn.result.agent">{{turn.result.rounds}} 轮检索 · {{turn.result.citations.length}} 处引用 · {{(turn.result.agent.elapsed_ms/1000).toFixed(2)}} 秒</small>
            </summary>
            <ol>
              <li v-for="(s,n) in turn.result.agent?.steps || turn.live" :key="n">
                <b>{{steps[s.node] || s.node}}</b>
                <small>{{s.round ? '第 '+s.round+' 轮 · ' : ''}}{{s.ms}} ms</small>
                <div>{{s.detail}}</div>
              </li>
            </ol>
            <small v-if="turn.result.agent">{{turn.result.agent.mode!=='extract' ? turn.result.agent.mode+' · '+turn.result.agent.calls+' 次调用 · '+turn.result.agent.tokens+' Token' : '本地离线模式'}} · {{turn.result.request_id}}</small>
          </details>
          <div class="answer"><template v-for="(part,n) in parts(turn.result)" :key="n"><button
            v-if="part.index!=null" class="link ref-link" :aria-label="'定位引用 '+part.text"
            @click="source(turn,part.index,true)">{{part.text}}</button><template v-else>{{part.text}}</template></template></div>
          <button class="cite" v-for="(c,j) in turn.result.citations" :key="j" @click="source(turn,j)">[{{j+1}}] {{c.title}} · {{c.location || '无法定位'}}　{{turn.show===j?'收起':'查看原文'}}</button>
          <blockquote v-if="turn.show!=null" :id="'cite-'+turn.result.request_id">
            <strong>{{turn.source.title}} · {{turn.source.location}}</strong>
            <div>{{turn.source.text}}</div>
            <button class="link" @click="source(turn,turn.show,true)">定位条款 ↗</button>
            <small v-if="turn.source.document_version"> · 版本 {{ turn.source.document_version }}</small>
            <details v-if="turn.source.parent_content"><summary>查看上级段落</summary>{{ turn.source.parent_content }}</details>
          </blockquote>
          <div class="rating" v-if="turn.result.status === 'answered'">
            <button v-for="(label,value) in {up:'有帮助',down:'没帮助'}" :key="value"
              :disabled="turn.saving" :aria-pressed="turn.rating===value" @click="rate(turn,value)">{{label}}</button>
            <button @click="turn.editing=!turn.editing;turn.notice=''">{{turn.editing?'收起':'补充意见'}}</button>
            <small role="status">{{turn.notice}}</small>
            <form v-if="turn.editing" @submit.prevent="rate(turn,turn.rating)">
              <textarea v-model="turn.comment" maxlength="500" aria-label="评价意见" placeholder="填写意见后选择上方评价"></textarea>
              <button :disabled="!turn.rating || turn.saving">保存</button>
            </form>
          </div>
          <details v-if="turn.result.trace && !turn.result.agent"><summary>查看处理记录</summary>
            <p>{{turn.result.trace.map(n=>steps[n]).join(' → ')}}</p>
            请求编号　{{turn.result.request_id}}
          </details>
        </article>
      </section>
      <footer>
        <div role="alert" v-if="error">{{error}}</div>
        <form @submit.prevent="submit(input)">
          <textarea v-model="input" aria-label="输入问题" placeholder="输入问题，按 Enter 发送" maxlength="1000" rows="2" @keydown.enter.exact="e=>{if(!e.isComposing){e.preventDefault();submit(input)}}" />
          <button type="submit" :disabled="busy || !ready">{{busy?'处理中':'发送 ↑'}}</button>
        </form>
        <small>{{health?.generation==='qwen' ? '问题和候选片段将发往百炼，请勿输入敏感信息' : health?.generation==='deepseek' ? '问题和命中片段将发往 DeepSeek，请勿输入敏感信息' : '原文摘录'}}</small>
      </footer>
    </main>
  </div>
</template>

<style scoped>
.usage-btn {font-size:14px;color:#156459;background:transparent;border:none;cursor:pointer;white-space:nowrap}
.agent-label {color:#126858;font-weight:600;letter-spacing:.08em;margin-top:16px}
.agent-log {padding:12px 16px;margin:10px 0 18px;background:#f3f8f7;border:1px solid #d5e7e3;border-radius:12px;font-size:14px;color:#214942;overflow-wrap:anywhere}
.agent-log summary {cursor:pointer;font-weight:600;line-height:1.8}
.agent-log small {color:#506966;font-weight:400;margin-left:.5em}
.agent-log ol {list-style:none;padding:0 0 0 6px;margin:14px 0}
.agent-log li {position:relative;padding:0 0 15px 18px;border-left:1px solid #a9ccc5;line-height:1.65}
.agent-log li:last-child {padding-bottom:0;border-color:transparent}
.agent-log li::before {position:absolute;content:'';width:9px;height:9px;border-radius:50%;background:#087663;left:-5px;top:6px}
.agent-log li div {font-size:13px;color:#47635e}
.agent-stats {width:min(410px,90vw);border:1px solid #dde7e6;border-radius:16px;padding:22px;color:#183c39}
.agent-stats::backdrop {background:#162c3b55}
.agent-stats dl div {display:flex;justify-content:space-between;padding:10px 0;border-bottom:1px solid #e1ecea}
.agent-stats dd {font-weight:700}
.agent-stats button {padding:8px 18px;border-radius:8px;color:white;background:#116858}
</style>
