<script setup>
import PixelBot from '../components/PixelBot.vue'
import ThemeToggle from '../components/ThemeToggle.vue'
import { BookOpen, ArrowRight, Eye, EyeOff } from 'lucide-vue-next'
import { ref, onMounted } from 'vue'
import { get, post } from '../api.js'
import { save, DEMO } from '../auth.js'

const reveal = ref(false)
const emit = defineEmits(['done', 'register'])
const username = ref(''), password = ref(''), error = ref(''), busy = ref(false)

const demoEnabled = ref(false)
onMounted(async () => {
  try { demoEnabled.value = (await get('health')).auth === 'demo' }
  catch { demoEnabled.value = false }
})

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
    <header class="gate-header">
      <div class="brand"><span class="brand-icon"><BookOpen :size="17" /></span>问答大脑</div>
      <ThemeToggle/>
    </header>
    <form class="card" @submit.prevent="submit">
      <PixelBot />
      <h1>欢迎回来</h1>
      <p class="lead">登录问答大脑，继续你的知识库会话。</p>
      <label>用户名
        <input v-model="username" autocomplete="username" maxlength="64" placeholder="请输入用户名" />
      </label>
      <label>密码
        <span class="password-wrap">
          <input v-model="password" :type="reveal?'text':'password'" autocomplete="current-password" maxlength="128" placeholder="请输入密码" />
          <button type="button" class="icon-btn" :aria-label="reveal ? '隐藏密码' : '显示密码'" @click="reveal=!reveal">
            <EyeOff v-if="reveal"/><Eye v-else/>
          </button>
        </span>
      </label>
      <div role="alert" v-if="error">{{ error }}</div>
      <button class="primary" type="submit" :disabled="busy">{{ busy ? '登录中' : '登录' }}</button>
      <p class="other">还没有账号？<button type="button" class="link" :disabled="busy" @click="emit('register')">去注册</button></p>
      <p v-if="demoEnabled" class="other demo"><button type="button" class="link" :disabled="busy" @click="demo">用演示身份浏览 <ArrowRight :size="15"/></button></p>
    </form>
  </div>
</template>
