<script setup>
import KnowledgeReader from './KnowledgeReader.vue'
import QualityPanel from './QualityPanel.vue'
import { ref, onMounted, onUnmounted } from 'vue'
import { FileText, Upload } from 'lucide-vue-next'
import { get, remove, uploadDocument } from '../api.js'
import AdminDialog from './AdminDialog.vue'

const reading = ref(null)
const props = defineProps({ library: Object, created: Boolean })
const emit = defineEmits(['close'])
const items = ref([]), total = ref(0), page = ref(1)
const busy = ref(false), error = ref(''), unavailable = ref(false), picker = ref()
const path = 'knowledge-bases/' + encodeURIComponent(props.library.id) + '/documents'

const labels = { parsing: '解析中', indexing: '正在建索引', ready: '可检索', failed: '处理失败' }
const reasons = {
  ocr_required: '扫描件需要先做文字识别', encrypted_pdf: '请先解除 PDF 加密',
  no_text: '没有可检索的文字', unsupported_encoding: '请转为 UTF-8 或 GB18030',
  interrupted: '服务重启，请重新上传', access_revoked: '管理权限已失效',
  index_failed: '索引构建失败，请检查检索服务', invalid_document: '内容损坏或格式不符',
  too_many_pages: 'PDF 超过 500 页', too_many_chunks: '片段过多，请拆分文档',
  too_much_text: '正文过长，请拆分文档', invalid_text: '文本格式无效',
  invalid_xlsx: 'XLSX 文件格式无效', xlsx_too_large: '工作簿或解压后的数据过大',
  invalid_pdf: 'PDF 格式无效', invalid_docx: 'DOCX 格式无效',
  library_unavailable: '原知识库不可用，请重新选择',
  docx_too_large: '解压后的文件超限', parse_failed: '解析失败，请检查文件'
}
const processing = item => ['parsing', 'indexing'].includes(item.status)
let timer, closed = false
onMounted(() => run())
onUnmounted(() => {
  closed = true
  clearTimeout(timer)
})

async function run(action, next = 1) {
  if (busy.value || closed) return
  clearTimeout(timer)
  busy.value = true
  error.value = ''
  const fetchPage = n => get(path + '?size=10&page=' + n)
  try {
    if (action) await action()
    if (closed) return
    let data = await fetchPage(next)
    if (!data.items.length && next > 1) {
      next = 1
      data = await fetchPage(next)
    }
    if (closed) return
    items.value = data.items
    total.value = data.total
    page.value = next
    unavailable.value = false
    if (data.items.some(processing)) timer = setTimeout(() => run(null, next), 1000)
  } catch (e) {
    if ([403, 404, 409].includes(e.status)) {
      items.value = []
      total.value = 0
      unavailable.value = true
    }
    error.value = e.status === 403 ? '你只有提问权限。请联系知识库管理员上传文档。' : e.message
  } finally {
    busy.value = false
  }
}
function upload(event) {
  const file = event.target.files[0]
  event.target.value = ''
  if (file) run(() => uploadDocument(path + '?background=true', file))
}
function discard(item) {
  if (window.confirm('确认从当前库移除「' + item.name + '」？依赖它的旧回答也将隐藏。'))
    run(() => remove(path + '/' + encodeURIComponent(item.id)), page.value)
}
</script>

<template>
  <AdminDialog class="docs-dialog" :title="created ? '知识库已创建' : '文档管理'" @close="emit('close')">
    <p class="tip">当前知识库 <strong>{{ library.name }}</strong></p>
    <div v-if="!unavailable" class="file-area">
      <input ref="picker" type="file" aria-label="上传文档" :disabled="busy" hidden
             accept=".pdf,.docx,.xlsx,.md,.markdown,.txt" @change="upload" />
      <button class="primary choose-file" :disabled="busy" @click="picker.click()"><Upload :size="16" />选择文件上传</button>
      <p>支持 PDF、DOCX、XLSX、Markdown 和 TXT</p>
      <p>单个文件最大 20 MiB</p>
    </div>
    <div class="kb-heading">
      <h3>文档列表 <span v-if="total">{{ total }}</span></h3>
      <button class="link" :disabled="busy" @click="run(null, page)">刷新</button>
    </div>
    <p v-if="error" role="alert">{{ error }}</p>
    <p v-else-if="!items.length" class="tip" role="status">{{ busy ? '正在加载…' : '还没有文档。上传后，等状态变为「可检索」就能提问。' }}</p>
    <div aria-live="polite">
      <div v-for="item in items" :key="item.id" class="doc-row">
        <FileText :size="17" />
        <div>
          <strong>{{ item.name }}</strong>
          <small :class="item.status">
            {{ labels[item.status] }}
            <template v-if="item.status === 'ready'"> · {{ item.chunk_count }} 个片段</template>
            <template v-if="item.error_code"> · {{ reasons[item.error_code] || item.error_code }}</template>
          </small>
        </div>
        <button v-if="item.status === 'ready'" class="link read-doc" @click="reading = item.id">查看全文</button>
        <button v-if="!processing(item)" class="link" :disabled="busy" @click="discard(item)">移除</button>
      </div>
    </div>
    <div v-if="total > 10" class="acts">
      <button class="ghost" :disabled="busy || page === 1" @click="run(null, page-1)">上一页</button>
      <span>第 {{ page }} 页，共 {{ Math.ceil(total/10) }} 页</span>
      <button class="ghost" :disabled="busy || page * 10 >= total" @click="run(null, page+1)">下一页</button>
    </div>
    <QualityPanel v-if="!unavailable" :kb="library.id"/>
    <div class="admin-actions">
      <button class="ghost" @click="emit('close')">{{ created && !items.length ? '稍后上传' : '完成' }}</button>
    </div>
  </AdminDialog>
  <KnowledgeReader v-if="reading" :library="library" :initial-id="reading" @close="reading = null" />
</template>
