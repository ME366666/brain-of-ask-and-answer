<script setup>
import { ref } from 'vue'
import { BookOpen, Folder, Pencil, Plus, Upload } from 'lucide-vue-next'
import { patch, post, remove } from '../api.js'
import KnowledgeReader from './KnowledgeReader.vue'
import AdminDialog from './AdminDialog.vue'

defineProps({ libraries: Array })
const emit = defineEmits(['changed', 'documents'])
const reading = ref(null)
const draft = ref(null), busy = ref(false), error = ref(''), notice = ref('')

function edit(item) {
  error.value = notice.value = ''
  draft.value = item ? { ...item, originalName: item.name } : { name: '', description: '' }
}

async function submit(retire = false) {
  if (busy.value || !draft.value) return
  const { id, name, description } = draft.value
  if (!retire && !name.trim()) return
  if (retire && !window.confirm('确认停用「' + draft.value.originalName + '」？此库将停止参与问答，文档将被移除，无法在页面恢复。')) return
  busy.value = true
  error.value = ''
  const path = 'knowledge-bases'
  try {
    const body = { name: name.trim(), description: description.trim() }
    let created
    if (retire) await remove(path + '/' + encodeURIComponent(id))
    else if (id) await patch(path + '/' + encodeURIComponent(id), body)
    else created = await post(path, body)
    draft.value = null
    notice.value = retire ? '知识库已停用' : id ? '知识库已更新' : '已创建「' + created.name + '」'
    emit('changed')
    if (created) emit('documents', created, true)
  } catch (e) {
    error.value = e.message || '保存失败，请稍后重试'
  } finally {
    busy.value = false
  }
}
</script>

<template>
  <section class="panel kb-library">
    <div class="kb-heading">
      <h2>知识库管理</h2>
      <button class="primary new-library" @click="edit()"><Plus :size="16" />新建知识库</button>
    </div>
    <p class="tip">资料入库后，全员都可以直接提问。使用 DeepSeek 时，问题和相关资料片段会发送至 DeepSeek。</p>
    <p v-if="notice" class="ok" role="status">{{ notice }}</p>
    <p v-if="!libraries.length" class="hint">还没有知识库，点击「新建知识库」开始。</p>
    <article v-for="item in libraries" :key="item.id" class="kb-row">
      <div class="kb-summary">
        <span class="folder-tile"><Folder :size="18" /></span>
        <div>
          <h3>{{ item.name }}</h3>
          <p v-if="item.description" :title="item.description">{{ item.description }}</p>
          <span class="kb-id" :title="item.id">编号 {{ item.id }}{{ item.from_hub ? " · 第一组知识中枢（只读）" : "" }}</span>
        </div>
      </div>
      <div class="kb-tools">
        <button class="ghost browse-docs" @click="reading = item"><BookOpen :size="15" />查看内容</button>
        <button v-if="!item.from_hub" class="ghost upload-docs" @click="emit('documents', item)"><Upload :size="15" />上传文档</button>
        <button v-if="item.editable" class="icon-btn edit-library" title="编辑知识库" :aria-label="'编辑「' + item.name + '」'"
                @click="edit(item)"><Pencil /></button>
      </div>
    </article>

    <KnowledgeReader v-if="reading" :library="reading" @close="reading = null" />
    <AdminDialog v-if="draft" class="kb-editor" :title="draft.id ? '编辑知识库' : '新建知识库'"
                 :busy="busy" @close="draft = null">
      <form @submit.prevent="submit()">
        <label>知识库名称
          <input v-model="draft.name" placeholder="例如：晋升制度" maxlength="80" required autofocus :disabled="busy" />
        </label>
        <label>说明 <span class="optional">选填</span>
          <textarea v-model="draft.description" placeholder="简单介绍这里存放哪些资料" rows="3"
                    maxlength="1000" :disabled="busy"></textarea>
        </label>
        <p class="tip" v-if="!draft.id">创建后可直接上传文档，入库后自动对全员开放。</p>
        <p v-if="error" role="alert">{{ error }}</p>
        <div class="admin-actions">
          <button v-if="draft.id" type="button" class="link danger" :disabled="busy" @click="submit(true)">停用知识库</button>
          <button type="button" class="ghost cancel" :disabled="busy" @click="draft = null">取消</button>
          <button type="submit" :disabled="busy || !draft.name.trim()">{{ busy ? '保存中…' : draft.id ? '保存修改' : '创建知识库' }}</button>
        </div>
      </form>
    </AdminDialog>
  </section>
</template>
