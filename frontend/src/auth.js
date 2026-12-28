// D 维护。令牌只存在本机浏览器，退出或过期即清空，不写进代码仓库，也不在页面显示。
import { ref } from 'vue'

const TOKEN = 'qa.token'
const PROFILE = 'qa.profile'

function load() {
  try { return JSON.parse(localStorage.getItem(PROFILE) || 'null') } catch { return null }
}

export const token = ref(localStorage.getItem(TOKEN) || '')
export const profile = ref(load())

export function save(access, user) {
  token.value = access
  profile.value = user || null
  localStorage.setItem(TOKEN, access)
  if (user) localStorage.setItem(PROFILE, JSON.stringify(user))
  else localStorage.removeItem(PROFILE)
}

export function clear() {
  sessionStorage.removeItem('qa.current')
  token.value = ''
  profile.value = null
  localStorage.removeItem(TOKEN)
  localStorage.removeItem(PROFILE)
}

// 演示身份沿用后端 DEMO 表，仅本机 ALLOW_DEMO=1 时可用，用来保留原有问答联调方式。
export const DEMO = { id: 'alice', username: 'demo-alice', role: 'demo', kb_ids: ['hr', 'fixture'] }

// 同一浏览器的其他标签页更换了身份，立即丢弃当前页的内存状态。
window.addEventListener('storage', event => {
  if ((event.key === TOKEN || event.key === null) && (localStorage.getItem(TOKEN) || '') !== token.value) {
    location.reload()
  }
})
