<script setup>
import { computed, ref } from 'vue'
import AdminDialog from './AdminDialog.vue'
import { put, remove } from '../api.js'

const props = defineProps({ library: Object, user: Object, libraries: Array, users: Array, me: Object })
const emit = defineEmits(['close', 'changed'])
const selected = ref(''), manualId = ref(''), permission = ref('read')
const busy = ref(false), error = ref('')
const manual = computed(() => props.me.role !== 'admin' || selected.value === 'manual')
const chosen = computed(() => manual.value ? manualId.value.trim() : selected.value)
const libraryId = computed(() => props.library?.id || chosen.value)
const accountId = computed(() => props.user?.id || chosen.value)
const accountName = computed(() => props.user?.username || props.users.find(u => u.id === accountId.value)?.username || accountId.value)
const libraryName = computed(() => props.library?.name || props.libraries.find(k => k.id === libraryId.value)?.name || libraryId.value)

async function change(revoke = false) {
  if (busy.value || !chosen.value) return
  error.value = ''
  if (!/^(?:[1-9]\d{0,9}|[a-f0-9]{32})$/.test(accountId.value)) {
    error.value = '请填写对方在「我的账号」中复制的账号 ID'
    return
  }
  const name = accountName.value, kb = libraryName.value
  if (revoke && !window.confirm('确认撤销 ' + name + ' 对「' + kb + '」的访问权限？')) return
  const path = 'knowledge-bases/' + encodeURIComponent(libraryId.value) + '/members/' + encodeURIComponent(accountId.value)
  busy.value = true
  try {
    if (revoke) await remove(path)
    else await put(path, { permission: permission.value })
    emit('changed', revoke ? '已撤销 ' + name + ' 对「' + kb + '」的权限' :
      '已允许 ' + name + (permission.value === 'read' ? ' 在「' + kb + '」中提问' : ' 管理「' + kb + '」'))
  } catch (e) {
    error.value = e.status === 403 ? '需要管理员或该知识库的管理权限' :
      e.status === 404 ? '账号或知识库不存在，请核对后重试' : e.message
  } finally {
    busy.value = false
  }
}
</script>

<template>
  <AdminDialog class="access-dialog" title="成员权限" :busy="busy" @close="emit('close')">
    <p class="tip" v-if="library">选择谁可以使用「<strong>{{ library.name }}</strong>」。上传资料无需给自己授权。</p>
    <p class="tip" v-else>选择要开放给 <strong>{{ user.username }}</strong> 的知识库。</p>
    <form @submit.prevent="change()">
      <label v-if="me.role === 'admin'">{{ library ? '成员' : '知识库' }}
        <select v-model="selected" :disabled="busy" autofocus @change="error = ''">
          <option disabled value="">{{ library ? '请选择成员' : '请选择知识库' }}</option>
          <template v-if="library">
            <option v-for="u in users" :key="u.id" :value="u.id">{{ u.username }}{{ u.id === me.id ? '（我）' : '' }}</option>
          </template>
          <template v-else>
            <option v-for="k in libraries" :key="k.id" :value="k.id">{{ k.name }} · {{ k.id }}</option>
          </template>
          <option value="manual">{{ library ? '其他成员，输入账号 ID' : '其他知识库，输入编号' }}</option>
        </select>
      </label>
      <label v-if="manual">{{ library ? '成员账号 ID' : '知识库编号' }}
        <input v-model.trim="manualId" :disabled="busy" :placeholder="library ? '请对方在「我的账号」中复制 ID' : '请输入知识库编号'"
               :maxlength="library ? 32 : 80" required />
      </label>
      <label>允许的操作
        <select v-model="permission" :disabled="busy">
          <option value="read">可提问</option>
          <option value="manage">可管理</option>
        </select>
      </label>
      <p class="tip">{{ permission === 'read' ? '可以向知识库提问并查看回答中的引用。' : '可以提问、上传或移除文档，也可以设置其他成员的权限。' }}</p>
      <p v-if="error" role="alert">{{ error }}</p>
      <div class="admin-actions">
        <button type="button" class="link danger" :disabled="busy || !chosen" @click="change(true)">撤销权限</button>
        <button type="button" class="ghost cancel" :disabled="busy" @click="emit('close')">取消</button>
        <button type="submit" :disabled="busy || !chosen">{{ busy ? '处理中…' : '保存权限' }}</button>
      </div>
    </form>
  </AdminDialog>
</template>
