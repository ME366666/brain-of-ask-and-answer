<script setup>
import PixelBot from '../components/PixelBot.vue'
import ThemeToggle from '../components/ThemeToggle.vue'
import { BookOpen, Eye, EyeOff } from 'lucide-vue-next'
import { ref } from 'vue'
import { post } from '../api.js'
import { save } from '../auth.js'

const reveal = ref(false)
const emit = defineEmits(['done', 'login'])
const username = ref(''), password = ref(''), again = ref(''), error = ref(''), notice = ref(''), busy = ref(false)

async function submit() {
  if (busy.value) return
  error.value = ''
  const name = username.value.trim()
  if (name.length < 2) { error.value = '用户名至少 2 个字符'; return }
  if (!/^[\w.-]+$/.test(name)) { error.value = '用户名只能用字母、数字、下划线、点和短横线'; return }
  if (password.value.length < 8) { error.value = '密码至少 8 个字符'; return }
  if (password.value !== again.value) { error.value = '两次输入的密码不一致'; return }
  busy.value = true
  try {
    await post('auth/register', { username: name, password: password.value })
    // 注册后直接换取令牌，省一次手输；角色固定为 employee，不接受自选。
    const data = await post('auth/login', { username: name, password: password.value })
    notice.value = '注册成功，正在进入问答页'
    save(data.access_token, data.user)
    emit('done')
  } catch (e) {
    error.value = e.status === 409 ? '该用户名已被占用，换一个再试' : e.message
  } finally { busy.value = false }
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
      <h1>创建账号</h1>
      <p class="lead">注册后即可提问，自动检索全部共享资料。</p>
      <label>用户名
        <input v-model="username" autocomplete="username" maxlength="64" placeholder="2–64 个字符，忽略大小写" />
      </label>
      <label>密码
        <span class="password-wrap">
          <input v-model="password" :type="reveal?'text':'password'" autocomplete="new-password" maxlength="128" placeholder="8–128 个字符" />
          <button type="button" class="icon-btn" :aria-label="reveal ? '隐藏密码' : '显示密码'" @click="reveal=!reveal">
            <EyeOff v-if="reveal"/><Eye v-else/>
          </button>
        </span>
      </label>
      <label>确认密码
        <input v-model="again" type="password" autocomplete="new-password" maxlength="128" placeholder="再输入一次" />
      </label>
      <div role="alert" v-if="error">{{ error }}</div>
      <p class="ok" v-if="notice">{{ notice }}</p>
      <button class="primary" type="submit" :disabled="busy">{{ busy ? '提交中' : '注册并进入' }}</button>
      <p class="other">已有账号？<button type="button" class="link" :disabled="busy" @click="emit('login')">去登录</button></p>
    </form>
  </div>
</template>
