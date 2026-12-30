<script setup>
import { ref, computed } from 'vue'
import { Check, ChevronDown, ChevronRight, Copy, FileText, MessageSquarePlus, ThumbsDown, ThumbsUp, PencilLine } from 'lucide-vue-next'
import PixelBot from './PixelBot.vue'

const props=defineProps(['latest','turn', 'steps', 'labels', 'busy', 'currentMode'])
const emit = defineEmits(['edit','source','rate','offline'])
const copyNotice = ref('')
async function copy(text) {
  try {
    await navigator.clipboard.writeText(text)
    copyNotice.value = '已复制'
  } catch { copyNotice.value = '请手动选中复制' }
  setTimeout(() => { copyNotice.value = '' }, 2300)
}
const stay=computed(()=>props.turn.result.agent?.conditions)
const amounts=computed(()=>stay.value ? props.turn.result.answer.split('\n').filter(s=>s.includes('　')).map(s=>s.split('　')):[])
const tips=computed(()=>{
  const result=props.turn.result
  if(result.agent?.outcome==='guide') return []
  if(stay.value) return ['再住一晚',stay.value.startsWith('经理')?'换成普通员工':'换成经理']
  if(result.citations.some(r=>r.text.includes('福利年假与法定年休假'))) return ['工龄12年，司龄3年，年假多少天？','我一年请假100天可以吗？']
  if(result.citations.filter(r=>r.text.includes('故障代码：')).length===1) return ['那它会影响采集吗？','那它严重吗？']
  if(result.answer.includes('不同假别')) return ['年假','病假需要哪些材料？']
  return []
})
function parts(result) {
  if(stay.value) result={...result,answer:result.answer.split('\n').filter(s=>!s.includes('　')).join('\n')}
  if(result.agent && /如需合计福利年假|（法定年休假 /.test(result.answer)) result={...result,answer:result.answer.split('\n\n')[0]}

  if (!result.citations.length) return [{text:result.answer}]
  return result.answer.split(/(\[\d+\])/).map((text, i) => {
    const index = Number(text.slice(1,-1))-1
    return i%2 && result.citations[index] ? {text,index} : {text}
  })
}
</script>

<template>
  <article class="turn">
    <div class="question">{{turn.question}}</div>
    <h3><PixelBot />问答大脑
      <small v-if="turn.result.agent?.outcome==='guide'">使用帮助</small>
      <small v-else role="status" :class="{working:turn.progress}">{{turn.progress || (turn.result.agent?.outcome==='clarify' ? '需要澄清' : turn.result.agent?.outcome==='partial' ? '部分回答' : labels[turn.result.status])}}</small>
      <span class="mode-label" v-if="turn.result.agent">{{ {deepseek:'DeepSeek', extract:'离线模式', qwen:'百炼'}[turn.result.agent.mode] }}</span>
    </h3>
    <details class="agent-log" v-if="turn.result.agent || turn.live?.length" :open="!!turn.progress">
      <summary><ChevronRight :size="15" />智能体执行过程
        <small v-if="turn.result.agent">{{turn.result.rounds}} 轮检索 · {{turn.result.citations.length}} 处引用 · {{(turn.result.agent.elapsed_ms/1000).toFixed(2)}} 秒</small>
      </summary>
      <ol>
        <li v-for="(s,n) in turn.result.agent?.steps || turn.live" :key="n">
          <b>{{steps[s.node] || s.node}}</b>
          <small>{{s.round ? '第 '+s.round+' 轮 · ' : ''}}{{s.ms}} ms</small>
          <div>{{s.detail}}</div>
        </li>
      </ol>
      <small v-if="turn.result.agent">{{turn.result.agent.mode!=='extract' ? turn.result.agent.mode+' · '+turn.result.agent.calls+' 次调用 · '+turn.result.agent.tokens+' Token' : '原文摘录'}} · {{turn.result.request_id}}</small>
    </details>
    <div class="answer"><template v-for="(part,n) in parts(turn.result)" :key="n"><button
      v-if="part.index!=null" class="link ref-link" :aria-label="'定位引用 '+part.text"
      @click="emit('source',turn,part.index,true)">{{part.text}}</button><template v-else>{{part.text}}</template></template></div>
    <button v-if="turn.result.agent?.mode==='deepseek' && ['unavailable','timeout','budget'].includes(turn.result.status) && currentMode==='deepseek'"
      class="link mode-fallback" :disabled="busy" @click="emit('offline')">切换到离线模式</button>
    <section v-if="amounts.length" class="estimate">
      <header>住宿核算 <button class="link" :disabled="busy" @click="emit('edit',stay)">修改条件</button></header>
      <dl><div v-for="[key,v] in amounts" :key="key"><dt>{{key}}</dt><dd>{{v}}</dd></div></dl>
    </section>
    <button class="cite" v-for="(c,j) in turn.result.citations" :key="j" @click="emit('source',turn,j)" :aria-expanded="turn.show===j">
      <FileText :size="16" /><span>[{{ j+1 }}] {{ c.title }} · {{ c.location || '无法定位' }}</span>
      <small>{{ turn.show===j?'收起':'查看原文' }}</small><ChevronDown :size="14"/>
    </button>
    <blockquote v-if="turn.show!=null" :id="'cite-'+turn.result.request_id">
      <strong>{{turn.source.title}} · {{turn.source.location}}</strong>
      <div>{{turn.source.text}}</div>
      <button class="link" @click="emit('source',turn,turn.show,true)">定位条款 ↗</button>
      <small v-if="turn.source.document_version"> · 版本 {{ turn.source.document_version }}</small>
      <details v-if="turn.source.parent_content"><summary>查看上级段落</summary>{{ turn.source.parent_content }}</details>
    </blockquote>
    <div class="rating" v-if="turn.result.status">
      <template v-if="turn.result.status==='answered'">
      <button v-for="(label,value) in {up:'有帮助',down:'没帮助'}" :key="value" class="icon-btn"
        :title="label" :aria-label="label" :disabled="turn.saving" :aria-pressed="turn.rating===value" @click="emit('rate',turn,value)">
        <component :is="value==='up' ? ThumbsUp : ThumbsDown"/>
      </button>
      <button class="icon-btn" title="补充意见" aria-label="补充意见" :aria-expanded="!!turn.editing"
        @click="turn.editing=!turn.editing;turn.notice=''"><MessageSquarePlus /></button>
      <button class="icon-btn" title="复制回答" aria-label="复制回答" @click="copy(turn.result.answer)">
        <Check v-if="copyNotice==='已复制'"/><Copy v-else/>
      </button>
      <small role="status">{{copyNotice || turn.notice}}</small>
      <form v-if="turn.editing" @submit.prevent="emit('rate',turn,turn.rating)">
        <textarea v-model="turn.comment" maxlength="500" aria-label="评价意见" placeholder="填写意见后选择上方评价"></textarea>
        <button class="primary" :disabled="!turn.rating || turn.saving">保存</button>
      </form>
      </template>
      <button class="icon-btn" aria-label="编辑问题" title="编辑后重新提问" :disabled="busy" @click="emit('edit',turn.question)"><PencilLine/></button>
    </div>
    <div class="followups" v-if="latest && tips.length && !busy">
      <button v-for="t in tips" :key="t" @click="emit('edit',t)">{{t}} ↗</button>
    </div>
    <details v-if="turn.result.trace && !turn.result.agent"><summary>查看处理记录</summary>
      <p>{{turn.result.trace.map(n=>steps[n]).join(' → ')}}</p>
      请求编号　{{turn.result.request_id}}
    </details>
  </article>
</template>
