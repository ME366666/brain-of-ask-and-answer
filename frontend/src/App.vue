<script setup>
import { ref } from 'vue'
import { post } from './api.js'
import { token, clear, DEMO } from './auth.js'
import LoginView from './views/LoginView.vue'
import RegisterView from './views/RegisterView.vue'
import AdminView from './views/AdminView.vue'
import ChatView from './views/ChatView.vue'

const hash = () => location.hash.replace(/^#\/?/, '')
const route = ref(hash())
const adminKb = ref('')
function admin(kb) { adminKb.value = kb; go('admin') }
window.addEventListener('hashchange', () => { route.value = hash() })

function go(name = '') { location.hash = '#/' + name }

async function logout() {
  const current = token.value
  try {
    if (current && current !== DEMO.username) await post('auth/logout')
  } catch {
    // 即使令牌过期或网络中断，也应从本机退出。
  } finally {
    if (token.value === current) {
      clear()
      go()
    }
  }
}
</script>

<template>
  <!-- 会话随身份销毁。退出和 401 都会卸载完整问答状态，包括未发送的输入。 -->
  <template v-if="token">
    <ChatView :key="token" :active="route !== 'admin'" @admin="admin" @logout="logout" />
    <AdminView :initial-kb="adminKb" v-if="route === 'admin'" />
  </template>
  <RegisterView v-else-if="route === 'register'" @done="go()" @login="go('login')" />
  <LoginView v-else @done="go()" @register="go('register')" />
</template>
