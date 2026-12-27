<script setup>
import { ref } from 'vue'
import { post } from '../api.js'
import { save, DEMO } from '../auth.js'

const emit = defineEmits(['done', 'register'])
const username = ref(''), password = ref(''), error = ref(''), busy = ref(false)

async function submit() {
  if (busy.value) return
  error.value = ''
  const name = username.value.trim()
  if (name.length < 2) { error.value = '用户名至少 2 个字符'; return }
  if (password.value.length < 8) { error.value = '密码至少 8 个字符'; return }
  busy.value = true
  try {
    const data = await post('auth/login', { username: name, password: password.value })
    save(data.access_token, data.user)
    emit('done')
  } catch (e) {
    error.value = e.status === 401 ? '账号或密码无效，也可能该账号已停用' : e.message
  } finally { busy.value = false }
}

function demo() {
  save('demo-alice', DEMO)
  emit('done')
}
</script>

<template>
  <div class="gate">
    <form class="card" @submit.prevent="submit">
      <div class="mark">§</div>
      <h1>登录问答大脑</h1>
      <p class="lead">用组内账号进入受权知识库。新注册账号初始没有任何库权限，需管理员授权后才能提问。</p>
      <label>用户名
        <input v-model="username" autocomplete="username" maxlength="64" placeholder="2–64 个字符，忽略大小写" />
      </label>
      <label>密码
        <input v-model="password" type="password" autocomplete="current-password" maxlength="128" placeholder="至少 8 个字符" />
      </label>
      <div role="alert" v-if="error">{{ error }}</div>
      <button type="submit" :disabled="busy">{{ busy ? '登录中' : '登录' }}</button>
      <p class="other">还没有账号？<button type="button" class="link" @click="emit('register')">去注册</button></p>
      <p class="other"><button type="button" class="link" @click="demo">用演示身份浏览（仅本机 ALLOW_DEMO）</button></p>
    </form>
  </div>
</template>
