<script setup>
import { onMounted, ref } from 'vue'
import { get, patch, post, remove } from '../api.js'

const emit = defineEmits(['changed', 'select'])
const rows = ref([])
const busy = ref(false)
const error = ref('')
const notice = ref('')
const draft = ref(null)
const endpoint = 'knowledge-bases'

async function refresh() {
  try {
    rows.value = await get(endpoint + '/managed')
  } catch (e) {
    rows.value = []
    error.value = e.message
  }
}

async function submit(retire = false) {
  if (busy.value || !draft.value) return
  const { id, name, description } = draft.value
  const path = endpoint + '/' + id
  if (retire && !window.confirm('停用「' + rows.value.find(row => row.id === id).name + '」并撤销全部成员权限？此操作无法在页面恢复。')) return
  busy.value = true
  notice.value = error.value = ''
  try {
    if (retire) await remove(path)
    else if (id) await patch(path, { name, description })
    else await post(endpoint, { name, description })
    notice.value = retire ? '已停用知识库' : '已保存知识库'
    draft.value = null
    emit('changed')
    await refresh()
  } catch (e) {
    error.value = e.message
  } finally {
    busy.value = false
  }
}

onMounted(refresh)
</script>

<template>
  <section class="panel">
    <h2>知识库管理</h2>
    <p class="tip">管理本租户自建库。新库由创建者管理，其他成员需单独授权。</p>
    <form v-if="draft" @submit.prevent="submit()">
      <label>名称<input v-model.trim="draft.name" required maxlength="80" :disabled="busy" /></label>
      <label>说明<input v-model.trim="draft.description" maxlength="1000" :disabled="busy" /></label>
      <div class="acts">
        <button :disabled="busy || !draft.name">保存</button>
        <button type="button" class="ghost" :disabled="busy" @click="draft = null">取消</button>
        <button v-if="draft.id" class="ghost danger" type="button" :disabled="busy" @click="submit(true)">停用原库</button>
      </div>
    </form>
    <button v-else :disabled="busy" @click="draft = { name: '', description: '' }">新建知识库</button>
    <p v-if="error" role="alert">{{ error }}</p>
    <p v-if="notice" class="ok" role="status">{{ notice }}</p>
    <article v-for="item in rows" :key="item.id">
      <strong>{{ item.name }}</strong>
      <p v-if="item.description" class="tip">{{ item.description }}</p>
      <code>{{ item.id }}</code>
      <div class="acts">
        <button class="ghost" :disabled="busy || !!draft" @click="draft = { ...item }">编辑</button>
        <button class="ghost" @click="emit('select', item.id)">填入授权栏</button>
      </div>
    </article>
  </section>
</template>

<style scoped>
article { margin-top: 1rem; padding-top: 1rem; border-top: 1px solid var(--line); overflow-wrap: anywhere; }
.admin button.danger { color: var(--danger); }
</style>
