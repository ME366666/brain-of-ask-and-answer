<script setup>
import { ref } from 'vue'
import { Folder, Pencil, Plus, Upload, Users } from 'lucide-vue-next'
import { patch, post, remove } from '../api.js'
import AdminDialog from './AdminDialog.vue'

defineProps({ libraries: Array, admin: Boolean, initialKb: String })
const emit = defineEmits(['changed', 'documents', 'access'])
const draft = ref(null), busy = ref(false), error = ref(''), notice = ref('')

function edit(item) {
  error.value = notice.value = ''
  draft.value = item ? { ...item, originalName: item.name } : { name: '', description: '' }
}

async function submit(retire = false) {
  if (busy.value || !draft.value) return
  const { id, name, description } = draft.value
  if (!retire && !name.trim()) return
  if (retire && !window.confirm('确认停用「' + draft.value.originalName + '」？所有成员会失去访问权限，文档将被移除，无法在页面恢复。')) return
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
      <button v-if="admin" class="primary new-library" @click="edit()"><Plus :size="16" />新建知识库</button>
    </div>
    <p class="tip" v-if="admin">上传文档来补充知识。需要让其他人使用时，再设置成员权限。</p>
    <p class="tip" v-else>有管理权限的成员可以上传文档、设置成员权限。</p>
    <p v-if="notice" class="ok" role="status">{{ notice }}</p>
    <p v-if="!libraries.length" class="hint">{{ admin ? '还没有知识库，点击「新建知识库」开始。' : '暂无可用知识库，请联系管理员。' }}</p>
    <article v-for="item in libraries" :key="item.id" class="kb-row">
      <div class="kb-summary">
        <span class="folder-tile"><Folder :size="18" /></span>
        <div>
          <h3>{{ item.name }} <small v-if="item.id === initialKb">当前使用</small></h3>
          <p v-if="item.description" :title="item.description">{{ item.description }}</p>
          <span class="kb-id" :title="item.id">编号 {{ item.id }}</span>
        </div>
      </div>
      <div class="kb-tools">
        <button class="ghost upload-docs" @click="emit('documents', item)"><Upload :size="15" />上传文档</button>
        <button class="ghost member-access" @click="emit('access', item)"><Users :size="15" />成员权限</button>
        <button v-if="item.editable" class="icon-btn edit-library" title="编辑知识库" :aria-label="'编辑「' + item.name + '」'"
                @click="edit(item)"><Pencil /></button>
      </div>
    </article>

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
        <p class="tip" v-if="!draft.id">创建后你可以直接上传文档，稍后再添加成员。</p>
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
