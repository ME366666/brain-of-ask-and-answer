// D 与 C 共同维护。本地身份由服务端映射，不能在请求体自报租户或用户。
const headers = { Authorization: 'Bearer demo-alice', 'Content-Type': 'application/json' }
async function send(path, options = {}) {
  const r = await fetch('/api/' + path, { headers, ...options })
  if (!r.ok) {
    const error = await r.json().catch(() => ({}))
    throw new Error(typeof error.detail === 'string' ? error.detail : '请求失败，请检查输入与后端状态')
  }
  return r
}
export async function get(path) { return (await send(path)).json() }
export async function ask(body, onEvent) {
  const res = await send('chat/stream', { method: 'POST', body: JSON.stringify(body) })
  const reader = res.body.getReader()
  const decoder = new TextDecoder()
  let pending = ''
  while (true) {
    const { done, value } = await reader.read()
    if (done) break
    pending += decoder.decode(value, {stream:true})
    const packets = pending.split('\n\n')
    pending = packets.pop()
    for (const packet of packets) {
      const [name, payload] = packet.split('\n')
      const kind = name.slice(7), data = JSON.parse(payload.slice(6))
      if (kind === 'error') throw new Error(data.message)
      onEvent(kind, data)
      if (kind === 'done') return
    }
  }
  throw new Error('连接中断，请刷新会话或重试')
}
