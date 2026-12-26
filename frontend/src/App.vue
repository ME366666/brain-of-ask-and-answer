<script setup>
import { ref, computed, onMounted, nextTick } from 'vue'
import { get, ask } from './api.js'
const bases = ref([]), kb = ref('hr'), history = ref([]), sid = ref(null)
const input = ref(''), rows = ref([]), busy = ref(false), error = ref('')
const feed = ref(), side = ref(false), health = ref(null)
const samples = computed(() => kb.value === 'hr' ? [
  '年休假需要提前几天申请？','请两天假需要谁审批？','漏打卡怎么补卡？','研发岗位试用期工资是多少？'
] : ['试用期员工如何申请年假？','年休假要提前几天申请？'])
const steps = {rewrite:'理解问题',retrieve:'检索资料',rerank:'筛选条款',generate:'整理答复',verify:'核对原文',fallback:'检查可答范围'}
const scroll = () => nextTick(() => { if (feed.value) feed.value.scrollTop = feed.value.scrollHeight })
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
  } catch(e) { error.value=e.message } finally { busy.value=false }
}
async function submit(q) {
  if (busy.value) return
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
    error.value=e.message
  } finally { busy.value=false }
}
async function source(turn,index) {
  if (turn.show===index) { turn.show=null; return }
  turn.show=null
  try {
    const data=await get('citations/'+turn.result.request_id+'/'+(index+1))
    turn.source=data;turn.show=index;scroll()
  } catch(e) {error.value=e.message}
}
onMounted(async () => {
  try { health.value=await get('health'); bases.value=await get('knowledge-bases'); await refresh() }
  catch { error.value='无法连接本地服务，请检查 8000 端口并刷新页面' }
})
</script>

<template>
  <div class="shell">
    <aside :class="{visible:side}">
      <div class="brand"><b>知</b> 问答大脑</div>
      <button class="new" :disabled="busy" @click="reset">＋　新建会话</button>
      <h4>最近会话</h4>
      <nav>
        <p v-if="!history.length">还没有会话记录</p>
        <button v-for="s in history" :key="s.id" :class="{active:sid===s.id}" :disabled="busy" @click="open(s)">{{s.title}}</button>
      </nav>
      <small>本地演示　/　Alice</small>
    </aside>
    <button class="veil" v-if="side" aria-label="关闭会话列表" @click="side=false"></button>
    <main>
      <header>
        <button class="menu" @click="side=true" aria-label="打开会话列表">☰</button>
        <select v-model="kb" :disabled="busy" @change="reset" aria-label="选择知识库">
          <option v-for="b in bases" :key="b.id" :value="b.id">{{b.name}}</option>
        </select>
        <span>{{health ? (health.search==='http' ? '接口联调' : health.search==='mock' ? '固定样本' : '本地检索') : '连接中'}} · {{health?.generation==='deepseek' ? 'DeepSeek Flash' : '原文摘录'}}</span>
      </header>
      <section ref="feed">
        <div class="welcome" v-if="!rows.length">
          <div class="mark">§</div>
          <h1>想查哪条制度？</h1>
          <p>{{kb==='hr' ? '从员工手册和考勤办法中查找条款，点开出处即可核对原文。' : '这里仅收录申请步骤，可用于测试资料不足时的答复。'}}</p>
          <div class="examples">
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
          <button type="submit" :disabled="busy">{{busy?'处理中':'发送 ↑'}}</button>
        </form>
        <small>{{health?.generation==='deepseek' ? '问题和命中片段将发往 DeepSeek，请勿输入敏感信息' : '本地摘录 · 不调用外部模型'}}</small>
      </footer>
    </main>
  </div>
</template>
