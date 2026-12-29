// D 与 C 共同维护。本地身份由服务端映射，不能在请求体自报租户或用户。
// 凭证取浏览器里的令牌；401 一律清空本地状态，由页面切回登录。
import { watch } from 'vue'
import { token, clear } from './auth.js'

// 换号或退出时终止旧会话的请求，包括仍在读取的 SSE。
let requests = new AbortController()
watch(token, () => {
  requests.abort()
  requests = new AbortController()
}, { flush: 'sync' })

function headers(extra = {}, json = false) {
  return {
    ...(json ? { 'Content-Type': 'application/json' } : {}),
    ...(token.value ? { token: token.value } : {}),
    ...extra,
  }
}

async function send(path, options = {}) {
  const json = Boolean(options.body) && !(options.body instanceof FormData)
  const signal = requests.signal
  const r = await fetch('/api/' + path, { cache: 'no-store', ...options, signal, headers: headers(options.headers, json) })
  signal.throwIfAborted()
  if (r.status === 401) {
    // 登录和注册失败的 401 由页面提示，不能当成"会话过期"清掉别人的登录状态。
    if (path !== 'auth/login' && path !== 'auth/register') clear()
    const expired = new Error('登录已过期，请重新登录')
    expired.status = 401
    throw expired
  }
  if (!r.ok) {
    const error = await r.json().catch(() => ({}))
    const failed = new Error(typeof error.detail === 'string' ? error.detail : '请求失败，请检查输入与后端状态')
    failed.status = r.status
    throw failed
  }
  if (r.status === 204) return r
  const mime = r.headers.get('content-type') || ''
  if (path === 'chat/stream' && !mime.includes('application/json')) return r
  const payload = await r.json()
  signal.throwIfAborted()
  if (typeof payload?.code !== 'string' || typeof payload.msg !== 'string') {
    return { json: async () => payload }
  }
  if (payload.code !== '200') {
    const status = Number(payload.code) || 500
    if (status === 401 && !['auth/login', 'auth/register'].includes(path)) clear()
    throw Object.assign(new Error(payload.msg), { status })
  }
  const data = payload.data
  if (Array.isArray(data?.list) && typeof data.total === 'number') data.items = data.list
  for (const user of [data, data?.user, ...(data?.items || [])]) {
    if (user?.role === 'ADMIN') user.role = 'admin'
    if (user?.role === 'USER') user.role = 'employee'
  }
  return { json: async () => data }
}

export async function get(path) { return (await send(path)).json() }

export async function post(path, body) {
  const r = await send(path, { method: 'POST', body: JSON.stringify(body) })
  return r.status === 204 ? null : r.json()
}

export async function put(path, body) {
  const r = await send(path, { method: 'PUT', body: JSON.stringify(body) })
  return r.status === 204 ? null : r.json()
}

export async function remove(path) { await send(path, { method: 'DELETE' }) }

export async function uploadDocument(path, file) {
  const body = new FormData()
  body.append('file', file)
  return (await send(path, { method: 'POST', body })).json()
}

export async function ask(body, onEvent) {
  const res = await send('chat/stream', { method: 'POST', body: JSON.stringify(body) })
  const reader = res.body.getReader()
  const decoder = new TextDecoder()
  let pending = ''
  try {
    while (true) {
      const { done, value } = await reader.read()
      if (done) break
      pending += decoder.decode(value, { stream: true })
      const packets = pending.replace(/\r\n/g, '\n').split('\n\n')
      pending = packets.pop()
      for (const packet of packets) {
        const [name, payload] = packet.split('\n')
        const kind = name.slice(7), data = JSON.parse(payload.slice(6))
        if (kind === 'error') {
          if (data.status === 401) clear()
          throw Object.assign(new Error(data.message), { status: data.status })
        }
        onEvent(kind, data)
        if (kind === 'done') return
      }
    }
    throw new Error('连接中断，请刷新会话或重试')
  } finally {
    await reader.cancel().catch(() => {})
    reader.releaseLock()
  }
}

export async function patch(path, body) {
  return (await send(path, { method: 'PATCH', body: JSON.stringify(body) })).json()
}
