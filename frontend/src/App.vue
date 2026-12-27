<script setup>
import { ref, computed, nextTick, watch } from 'vue'
import { get, post, ask } from './api.js'
import { token, profile, clear } from './auth.js'
import LoginView from './views/LoginView.vue'
import RegisterView from './views/RegisterView.vue'
import AdminView from './views/AdminView.vue'

const hash = () => location.hash.replace(/^#\/?/, '')
const route = ref(hash())
const bases = ref([]), kb = ref(''), history = ref([]), sid = ref(null)
const input = ref(''), rows = ref([]), busy = ref(false), error = ref('')
const feed = ref(), side = ref(false), health = ref(null)

// 未登录只放行登录和注册；已登录才进问答页或管理页。
const page = computed(() => !token.value ? (route.value === 'register' ? 'register' : 'login')
  : route.value === 'admin' ? 'admin' : 'chat')
const ready = computed(() => bases.value.length > 0)
const samples = computed(() => kb.value === 'hr' ? [
  '年休假需要提前几天申请？','请两天假需要谁审批？','漏打卡怎么补卡？','研发岗位试用期工资是多少？'
] : ['试用期员工如何申请年假？','年休假要提前几天申请？'])
const steps = {rewrite:'理解问题',retrieve:'检索资料',rerank:'筛选条款',generate:'整理答复',verify:'核对原文',fallback:'检查可答范围'}
const scroll = () => nextTick(() => { if (feed.value) feed.value.scrollTop = feed.value.scrollHeight })

function go(name) { location.hash = name ? '#/' + name : '#/' }
function enter() { go('') }
window.addEventListener('hashchange', () => { route.value = hash() })

async function refresh() { history.value = await get('sessions?size=100') }
function reset() {
  if (busy.value) return
  rows.value = []; sid.value = null; input.value = ''; error.value = ''; side.value = false
}
async function open(item) {
  if (busy.value) return
  reset(); busy.value = true
  try {
    const turns = []
    for (let page=1;;page++) {
      const block = await get('sessions/' + item.id + '/messages?page=' + page)
      turns.push(...block)
      if (block.length < 50) break
    }
    kb.value = item.kb_id; sid.value = item.id; rows.value = turns; scroll()
  } catch(e) { if (e.status !== 401) error.value=e.message } finally { busy.value=false }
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
      if (kind==='progress') turn.progress=steps[payload.node]
      if (kind==='delta') { turn.progress=''; turn.result.answer+=payload.text }
      if (kind==='done') { turn.result=payload; sid.value=payload.session_id; turn.progress='' }
      scroll()
    })
    await refresh()
  } catch(e) {
    turn.progress=''
    if (!turn.result.status) turn.result.answer='本轮未完成，请重试。'
    if (e.status !== 401) error.value=e.message
  } finally { busy.value=false }
}
async function source(turn,index) {
  if (turn.show===index) { turn.show=null; return }
  turn.show=null
  try {
    const data=await get('citations/'+turn.result.request_id+'/'+(index+1))
    turn.source=data;turn.show=index;scroll()
  } catch(e) { if (e.status !== 401) error.value=e.message }
}
async function logout() {
  // 演示身份没有服务端会话，退出只在本地清空；真实令牌同时撤销当前凭证。
  try { await post('auth/logout') } catch (e) { /* 凭证已过期同样直接清空 */ }
  clear(); rows.value=[]; history.value=[]; sid.value=null; health.value=null; bases.value=[]
  go('')
}
async function boot() {
  if (!token.value) return
  try {
    health.value = await get('health')
    bases.value = await get('knowledge-bases')
    if (bases.value.length && !bases.value.some(b => b.id === kb.value)) kb.value = bases.value[0].id
    await refresh()
    error.value = ''
  } catch (e) {
    if (e.status !== 401) error.value = '无法连接本地服务，请检查 8000 端口并刷新页面'
  }
}
watch(token, value => {
  if (value) {
    // 保留当前地址里的 #/admin，刷新管理页不会被拽回问答页。
    boot()
  } else {
    rows.value=[]; history.value=[]; bases.value=[]; sid.value=null; health.value=null
  }
}, { immediate: true })
</script>

<template>
  <LoginView v-if="page==='login'" @done="enter" @register="go('register')" />
  <RegisterView v-else-if="page==='register'" @done="enter" @login="go('login')" />
  <AdminView v-else-if="page==='admin'" />
  <div class="shell" v-else>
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
        <button type="button" class="link" @click="go('admin')">账号与授权</button>
        <button type="button" class="link" @click="logout">退出</button>
      </small>
    </aside>
    <button class="veil" v-if="side" aria-label="关闭会话列表" @click="side=false"></button>
    <main>
      <header>
        <button class="menu" @click="side=true" aria-label="打开会话列表">☰</button>
        <select v-if="ready" v-model="kb" :disabled="busy" @change="reset" aria-label="选择知识库">
          <option v-for="b in bases" :key="b.id" :value="b.id">{{b.name}}</option>
        </select>
        <span v-else>未获授权知识库</span>
        <span class="state">{{health ? (health.search==='http' ? '接口联调' : health.search==='mock' ? '固定样本' : '本地检索') : '连接中'}} · {{health?.generation==='deepseek' ? 'DeepSeek Flash' : '原文摘录'}}</span>
        <button class="act" @click="go('admin')">账号</button>
        <button class="act" @click="logout">退出</button>
      </header>
      <section ref="feed">
        <div class="welcome" v-if="!rows.length">
          <div class="mark">§</div>
          <h1>想查哪条制度？</h1>
          <p v-if="!ready">当前账号还没有知识库权限，先到「账号与授权」查看自己的授权状态，或请管理员授权后再提问。</p>
          <p v-else-if="kb==='hr'">从员工手册和考勤办法中查找条款，点开出处即可核对原文。</p>
          <p v-else>这里仅收录申请步骤，可用于测试资料不足时的答复。</p>
          <div class="examples" v-if="ready">
            <button v-for="q in samples" :key="q" :disabled="busy" @click="submit(q)">{{q}} <span>↗</span></button>
          </div>
        </div>
        <article v-for="(turn,i) in rows" :key="i">
          <div class="question">{{turn.question}}</div>
          <h3>问答大脑 <small>{{turn.progress}}</small></h3>
          <div class="answer">{{turn.result.answer}}</div>
          <button class="cite" v-for="(c,j) in turn.result.citations" :key="c.chunk_id" @click="source(turn,j)">[{{j+1}}] {{c.title}} · {{c.location}}　{{turn.show===j?'收起':'查看原文'}}</button>
          <blockquote v-if="turn.show!=null">{{turn.source.text}}</blockquote>
          <details v-if="turn.result.trace"><summary>查看处理记录</summary>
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
        <small>{{health?.generation==='deepseek' ? '问题和命中片段将发往 DeepSeek，请勿输入敏感信息' : '本地摘录 · 不调用外部模型'}}</small>
      </footer>
    </main>
  </div>
</template>
