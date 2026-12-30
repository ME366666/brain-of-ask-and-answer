<script setup>
import { ref, watch } from 'vue'
import { get } from '../api.js'
const props = defineProps(['kb'])
const data = ref(), error = ref(''), loading = ref(false)
let revision=0
watch(()=>props.kb,()=>{revision++; data.value=null; error.value=''; loading.value=false})
async function inspect(){
  const id=++revision
  loading.value=true; error.value=''; data.value=null
  try {
    const report=await get('knowledge-bases/'+encodeURIComponent(props.kb)+'/documents/analysis/quality')
    if(id===revision) data.value=report
  } catch(e){if(id===revision) error.value='暂时无法查看，请检查连接和管理权限。'}
  finally{if(id===revision) loading.value=false}
}
</script>
<template>
  <section class="quality">
    <button type="button" class="link" :disabled="loading || !kb" @click="inspect">{{loading?'正在统计…':data?'刷新质量报告':'查看知识库质量'}}</button>
    <p v-if="error" role="alert">{{error}}</p>
    <template v-if="data">
      <dl>
        <div v-for="[name,count] in [['文档',data.documents],['片段',data.chunks],['疑似重复片段',data.duplicate],['解析失败',data.failed],['完整回答',data.outcomes.answered||0],['部分回答',data.outcomes.partial||0],['待澄清',data.outcomes.clarify||0],['拒答与冲突',(data.outcomes.refused||0)+(data.outcomes.conflict||0)]]" :key="name"><dt>{{name}}</dt><dd>{{count}}</dd></div>
      </dl>
      <p>最近 200 条记录中有 {{data.total}} 条有效智能体问答 · 平均耗时 {{data.average==null?'—':data.average+' ms'}} · 好评 {{data.positive}} / {{data.votes}} 条评价</p>
      <p>待补充主题　{{data.gaps.map(([label,n])=>label+'（'+n+'）').join('、') || '暂无'}}</p>
      <small>同一问题可涉及多个主题。重复统计仅比较去除空白后相同的长片段。</small>
    </template>
  </section>
</template>
<style scoped>
.quality{padding:14px 0;border-top:1px solid var(--line);margin-top:16px}
dl{display:grid;grid-template-columns:repeat(auto-fit,minmax(112px,1fr));gap:14px;margin:18px 0}
dt,small{font-size:12px;color:var(--secondary)}
dd{font-size:22px;font-weight:600;font-variant-numeric:tabular-nums}
p{margin:8px 0;line-height:1.7}
</style>
