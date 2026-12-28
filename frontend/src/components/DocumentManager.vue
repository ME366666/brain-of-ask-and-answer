<script setup>
import { ref, watch, onMounted } from 'vue'
import { get, remove, uploadDocument } from '../api.js'

const props = defineProps({ kb: String })
const items = ref([]), total = ref(0), page = ref(1)
const busy = ref(false), message = ref(''), mode = ref('')
const path = () => 'knowledge-bases/' + encodeURIComponent(props.kb) + '/documents'

onMounted(async () => {
  try { mode.value = (await get('health')).search }
  catch { mode.value = 'unavailable' }
})
watch(() => props.kb, () => {
  items.value = []
  total.value = 0
  page.value = 1
  message.value = ''
})

async function run(action, next = 1) {
  if (busy.value || !props.kb) return
  const url = path()
  busy.value = true
  message.value = ''
  try {
    if (action) await action(url)
    const data = await get(url + '?size=10&page=' + next)
    if (url !== path()) return
    items.value = data.items
    total.value = data.total
    page.value = next
    message.value = '共 ' + data.total + ' 份文档'
  } catch (e) {
    items.value = []
    message.value = e.message
  } finally { busy.value = false }
}
function upload(event) {
  const file = event.target.files[0]
  event.target.value = ''
  if (file) run(url => uploadDocument(url, file))
}
function discard(item) {
  if (window.confirm('确认从当前库移除「' + item.name + '」？依赖它的旧回答也将隐藏。'))
    run(url => remove(url + '/' + encodeURIComponent(item.id)))
}
</script>

<template>
  <section class="panel">
    <h2>文档管理</h2>
    <p v-if="mode !== 'local'" class="tip">本页只管理本地资料。远程模式请在知识中枢管理文档。</p>
    <template v-else>
      <p class="tip">当前库 {{ kb || '未选择' }} · 在上方授权栏切换。支持 PDF、DOCX、Markdown 和 TXT，最大 20 MiB。</p>
      <div class="acts">
        <button :disabled="!kb || busy" @click="run()">查看文档</button>
        <input type="file" aria-label="上传文档" :disabled="!kb || busy" accept=".pdf,.docx,.md,.markdown,.txt" @change="upload" />
      </div>
      <p role="status">{{ busy ? '处理中…' : message }}</p>
      <div v-for="item in items" :key="item.id" class="acts">
        <span>{{ item.name }} · {{ item.chunk_count }} 个片段</span>
        <button class="ghost" :disabled="busy" @click="discard(item)">移除</button>
      </div>
      <div v-if="total > 10" class="acts">
        <button :disabled="busy || page === 1" @click="run(null,page-1)">上一页</button>
        <button :disabled="busy || page*10 >= total" @click="run(null,page+1)">下一页</button>
      </div>
    </template>
  </section>
</template>
