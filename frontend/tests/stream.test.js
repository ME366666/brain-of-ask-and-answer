import { test } from 'node:test'
import assert from 'node:assert/strict'

globalThis.window = new EventTarget()
globalThis.localStorage = { getItem: () => null }
const { ask } = await import('../src/api.js')

function reply(text) {
  globalThis.fetch = async () => new Response(new ReadableStream({
    start(controller) {
      for (const byte of new TextEncoder().encode(text)) controller.enqueue(Uint8Array.of(byte))
      controller.close()
    }
  }))
}

for (const newline of ['\n', '\r\n']) {
  test('split UTF-8, progress and a single terminal event ' + JSON.stringify(newline), async () => {
    const done = 'event: done\ndata: {"answer":"好"}\n\n'
    reply(('event: progress\ndata: {"node":"verify"}\n\nevent: delta\ndata: {"text":"好"}\n\n'
      + done + done).replaceAll('\n', newline))
    const events = []
    await ask({}, (kind, data) => events.push([kind, data]))
    assert.deepEqual(events, [['progress',{node:'verify'}], ['delta',{text:'好'}], ['done',{answer:'好'}]])
  })
}

test('truncated stream is not a completed answer', async () => {
  reply('event: delta\ndata: {"text":"残"}\n\n')
  await assert.rejects(ask({}, () => {}), /连接中断/)
})

for (const kind of ['done', 'error']) {
  test('release open stream on '+kind, async () => {
    let cancelled = false
    globalThis.fetch = async () => new Response(new ReadableStream({
      start(c) { c.enqueue(new TextEncoder().encode('event: '+kind+'\ndata: {"message":"中断"}\n\n')) },
      cancel() { cancelled = true }
    }))
    const action = ask({}, () => {})
    if (kind==='error') await assert.rejects(action,/中断/)
    else await action
    assert.equal(cancelled,true)
  })
}

test('course token, business errors, roles and pagination', async () => {
  const { get } = await import('../src/api.js')
  const { token } = await import('../src/auth.js')
  token.value = 'test-login'
  globalThis.fetch = async (_, options) => {
    assert.equal(options.headers.token, 'test-login')
    return Response.json({ code: '200', msg: 'ok', data: { total: 1, list: [{ role: 'ADMIN' }] } })
  }
  assert.equal((await get('users')).items[0].role, 'admin')
  globalThis.fetch = async () => Response.json({ code: '403', msg: '无权限', data: null })
  await assert.rejects(ask({}, () => {}), { status: 403 })
})
