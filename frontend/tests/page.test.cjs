// Run from the repository root with jsdom available and PYTHON pointing at the project Python.
const { JSDOM } = require('jsdom')
const { spawn } = require('node:child_process')
const fs = require('node:fs')
const assert = require('node:assert/strict')
const test = require('node:test')
const bridge = spawn(process.env.PYTHON || 'python', ['frontend/tests/bridge.py'], {
  stdio: ['pipe', 'pipe', 'inherit'],
})
const pending = new Map(),
  calls = []
require('node:readline')
  .createInterface({ input: bridge.stdout })
  .on('line', (line) => {
    const { id, status, body } = JSON.parse(line)
    pending.get(id)(new Response(status === 204 ? null : body, { status }))
    pending.delete(id)
  })
function page(storage = {}) {
  const dom = new JSDOM(fs.readFileSync('backend/web/index.html', 'utf8'), {
    url: 'http://localhost',
    runScripts: 'outside-only',
  })
  const w = dom.window,
    d = w.document
  Object.assign(w.sessionStorage, storage.session)
  Object.assign(w.localStorage, storage.local)
  w.HTMLDialogElement.prototype.showModal = function () {
    this.open = true
  }
  w.HTMLDialogElement.prototype.close = function () {
    this.open = false
  }
  w.Element.prototype.scrollIntoView = function () {}
  w.TextDecoder = TextDecoder
  w.fetch = (url, opts) =>
    new Promise((resolve) => {
      const id = calls.length
      calls.push(url)
      pending.set(id, resolve)
      bridge.stdin.write(JSON.stringify({ url, id, ...opts }) + '\n')
    })
  w.eval(fs.readFileSync('backend/web' + new URL(d.querySelector('script').src).pathname, 'utf8'))
  return w
}
test('编译页面与真实接口联调', async (t) => {
  t.after(() => bridge.stdin.end())
  let w = page()
  const one = (s) => w.document.querySelector(s)
  const all = (s) => [...w.document.querySelectorAll(s)]
  const click = (s) => one(s).click()
  const wait = async (fn) => {
    for (let i = 0; i < 500; i++) {
      if (fn()) return
      await new Promise((r) => setTimeout(r, 10))
    }
    assert.fail(String(fn) + ' ' + w.document.body.textContent)
  }
  const fill = (el, value, type = 'input') => {
    el.value = value
    el.dispatchEvent(new w.Event(type, { bubbles: true }))
  }
  await wait(() => one('.gate .link'))
  click('.gate .link')
  await wait(() => one('input[autocomplete=new-password]'))
  fill(one('input'), 'test-d')
  all('input[type=password]').forEach((el) => fill(el, 'temporary-test'))
  click('.gate button[type=submit]')
  await wait(() => one('.welcome .link'))
  assert(one('footer button[type=submit]').disabled)
  const uid = JSON.parse(w.localStorage.getItem('qa.profile')).id
  await w.fetch('fixture-grant', { uid })
  w.dispatchEvent(new w.Event('focus'))
  await wait(() => one('.examples button'))
  click('header .act')
  await wait(() => one('input[type=file]'))
  const viewDocs = () => one('input[type=file]').parentElement.querySelector('button')
  await wait(() => !viewDocs().disabled)
  viewDocs().click()
  await wait(() => w.document.body.textContent.includes('考勤与请假管理办法'))
  fill(one('input[list=kb-ids]'), 'fixture')
  await wait(() => !w.document.body.textContent.includes('考勤与请假管理办法'))
  w.location.hash = '#/'
  await wait(() => one('.examples button'))
  click('.examples button')
  await wait(() => one('.cite'))
  await w.fetch('fixture-revoke', { uid })
  w.dispatchEvent(new w.Event('focus'))
  await wait(() => one('.welcome .link'))
  assert.equal(one('article'), null)
  assert.equal(one('nav button'), null)
  w = page({ session: { ...w.sessionStorage }, local: { ...w.localStorage } })
  await wait(() => one('.welcome .link'))
  assert.equal(one('article'), null)
  click('aside [aria-label="退出登录"]')
  await wait(() => all('.gate .link').length === 2)
  all('.gate .link')[1].click()
  await wait(() => one('footer textarea'))
  fill(one('footer textarea'), '  \n ')
  click('footer button[type=submit]')
  await wait(() => one('[role=alert]'))
  assert.equal(calls.filter((x) => x === '/api/chat/stream').length, 1)
  fill(one('footer textarea'), '年假提前几天申请？')
  click('footer button[type=submit]')
  click('footer button[type=submit]')
  await wait(() => one('.cite'))
  assert.equal(calls.filter((x) => x === '/api/chat/stream').length, 2)
  assert.equal(all('.question').length, 1)
  assert.match(one('.agent-log').textContent, /规划任务/)
  assert.match(one('.agent-log').textContent, /核对原文/)
  click('button[aria-label="切换到深色模式"]')
  await wait(() => w.document.documentElement.dataset.theme === 'dark')
  click('button[aria-label="切换到浅色模式"]')
  await wait(() => w.document.documentElement.dataset.theme === 'light')
  await wait(() => !one('.new').disabled)
  w.dispatchEvent(new w.KeyboardEvent('keydown', { key: 'k', ctrlKey: true }))
  await wait(() => one('dialog.finder[open] input'))
  fill(one('.finder input'), '没有这个问题')
  await wait(() => one('.finder .hint')?.textContent.includes('没有找到'))
  fill(one('.finder input'), '年假')
  await wait(() => one('.finder-list button')?.textContent.includes('年假提前几天申请'))
  click('.finder button[aria-label="关闭搜索"]')
  await wait(() => !one('dialog.finder[open]'))
  click('.usage-btn')
  await wait(() => one('.agent-stats dl'))
  assert.equal(one('.agent-stats dd').textContent,'1')
  click('.agent-stats button')
  const answer = one('.answer').textContent
  click('.answer button')
  await wait(() => one('mark'))
  assert.match(one('mark').textContent, /第十九条/)
  assert.equal(one('mark div').textContent, one('blockquote div').textContent)
  click('dialog[open] .bar button')
  click('.rating button')
  await wait(() => one('.rating button[aria-pressed=true]'))
  click('.rating button:nth-child(3)')
  await wait(() => one('.rating textarea'))
  fill(one('.rating textarea'), '希望补充办理流程')
  click('.rating button:nth-child(2)')
  await wait(() => one('.rating button:nth-child(2)[aria-pressed=true]'))
  w = page({ session: { ...w.sessionStorage }, local: { ...w.localStorage } })
  await wait(() => one('.rating button:nth-child(2)[aria-pressed=true]'))
  assert.equal(one('.answer').textContent, answer)
  click('.rating button:nth-child(3)')
  await wait(() => one('.rating textarea'))
  assert.equal(one('.rating textarea').value, '希望补充办理流程')
  const firstId = JSON.parse(w.sessionStorage.getItem('qa.current')).sid
  fill(one('footer textarea'), '请两天假需要谁审批？')
  click('footer button[type=submit]')
  await wait(() => all('.question').length === 2 && !one('footer button[type=submit]').disabled)
  assert.equal(JSON.parse(w.sessionStorage.getItem('qa.current')).sid, firstId)
  w = page({ session: { ...w.sessionStorage }, local: { ...w.localStorage } })
  await wait(() => all('.question').length === 2)
  assert.deepEqual(
    all('.question').map((q) => q.textContent),
    ['年假提前几天申请？', '请两天假需要谁审批？'],
  )
  assert.equal(one('.answer').textContent, answer)
  assert(one('.cite'))
  click('.new')
  await wait(() => !one('article'))
  fill(one('footer select'), 'fixture', 'change')
  await wait(() => one('.examples'))
  click('.examples button:last-child')
  await wait(() => one('article h3 small')?.textContent === '依据不足')
  assert.notEqual(JSON.parse(w.sessionStorage.getItem('qa.current')).sid, firstId)
  assert.match(one('.agent-log').textContent, /需要补查/)
  assert.equal(all('.cite').length, 0)
  assert.equal(all('article').length, 1)
  await wait(() => !one('footer select').disabled)
  fill(one('footer select'), 'enterprise', 'change')
  await wait(() => one('.examples button')?.textContent.includes('ERR-3011'))
  click('.examples button')
  await wait(() => one('.cite'))
  assert.match(one('.cite').textContent, /故障代码.*第7行/)
  assert.match(one('.answer').textContent, /RS485/)
  click('.answer button')
  await wait(() => one('mark'))
  assert.match(one('mark').textContent, /ERR-3011/)
  click('dialog[open] .bar button')
  await wait(() => !one('footer button[type=submit]').disabled)
  fill(one('footer textarea'), '那它影响采集吗？')
  click('footer button[type=submit]')
  await wait(() => all('.answer').length===2 && !one('footer button[type=submit]').disabled)
  assert.match(all('.answer')[1].textContent,/是否影响采集：部分/)
  click('.model-btn')
  await wait(() => one('.mode-option'))
  assert(one('.mode-option').disabled)
  assert.equal(one('.model-btn').textContent.trim(),'离线模式')
  await w.fetch('fixture-model')
  w.dispatchEvent(new w.Event('focus'))
  await wait(() => one('.mode-option small')?.textContent.includes('当前知识库'))
  fill(one('footer select'), 'fixture', 'change')
  await wait(() => one('.model-btn').textContent.includes('DeepSeek'))
  if (!one('.mode-option')) click('.model-btn')
  await wait(() => one('.mode-option'))
  assert.equal(one('.mode-option').getAttribute('aria-pressed'),'true')
  fill(one('footer textarea'),'年假如何申请？')
  click('.mode-option:last-child')
  await wait(() => one('.model-btn').textContent.includes('离线'))
  assert.equal(one('footer textarea').value,'年假如何申请？')
  click('footer button[type=submit]')
  await wait(() => one('.cite') && !one('.model-btn').disabled)
  assert.equal(one('.mode-label').textContent,'离线模式')
  w = page({ session: { ...w.sessionStorage }, local: { ...w.localStorage } })
  await wait(() => one('.cite') && !one('.model-btn').disabled)
  assert.equal(one('.model-btn').textContent.trim(),'离线模式')
  click('.model-btn')
  await wait(() => one('.mode-option'))
  click('.mode-option')
  await wait(() => one('.privacy')?.textContent.includes('DeepSeek'))
  fill(one('footer textarea'),'年假如何申请？')
  click('footer button[type=submit]')
  await wait(() => one('.mode-fallback') && !one('.model-btn').disabled)
  assert.deepEqual(all('.mode-label').map(el=>el.textContent),['离线模式','DeepSeek'])
  click('.mode-fallback')
  await wait(() => one('.model-btn').textContent.includes('离线'))
  assert.equal(all('.question').length,2)
  w = page({ session: { ...w.sessionStorage }, local: { ...w.localStorage } })
  await wait(() => all('.mode-label').length===2)
  assert.deepEqual(all('.mode-label').map(el=>el.textContent),['离线模式','DeepSeek'])

  const current = () => JSON.parse(w.sessionStorage.getItem('qa.current')).sid
  const activeId = current()
  const total = all('nav .session-row').length
  const activeDelete = 'nav .selected .delete-session'
  await wait(() => one(activeDelete) && !one(activeDelete).disabled)
  fill(one('footer textarea'), '尚未提交的草稿')
  click(activeDelete)
  await wait(() => one('.delete-dialog[open] strong')?.textContent.includes('年假如何申请'))
  click('.delete-actions button')
  await wait(() => !one('.delete-dialog[open]'))
  assert.equal(calls.filter(url => url === '/api/sessions/' + activeId).length, 0)

  // Deleting from search must leave the current conversation and its draft intact.
  w.dispatchEvent(new w.KeyboardEvent('keydown', { key: 'k', ctrlKey: true }))
  await wait(() => one('.finder[open]'))
  fill(one('.finder input'), '年假提前几天申请')
  await wait(() => all('.finder .session-row').length === 1)
  click('.finder .delete-session')
  await wait(() => one('.delete-dialog[open] strong')?.textContent.includes('年假提前几天申请'))
  const fetch = w.fetch
  w.fetch = async () => new Response('{"detail":"unavailable"}', { status: 503 })
  click('.confirm-delete')
  await wait(() => one('.delete-dialog[open] [role=alert]'))
  w.fetch = fetch
  assert.equal(all('nav .session-row').length, total)
  click('.confirm-delete')
  click('.confirm-delete')
  await wait(() => !one('.delete-dialog[open]') && one('.finder .hint'))
  assert.equal(calls.filter(url => url === '/api/sessions/' + firstId).length, 1)
  click('.finder button[aria-label="关闭搜索"]')
  assert.equal(current(), activeId)
  assert.equal(one('footer textarea').value, '尚未提交的草稿')
  assert.equal(all('.question').length, 2)

  click(activeDelete)
  await wait(() => one('.delete-dialog[open]'))
  click('.confirm-delete')
  await wait(() => !one('.delete-dialog[open]') && !one('article'))
  assert.equal(current(), null)
  assert.equal(one('footer textarea').value, '')
  w = page({ session: { ...w.sessionStorage }, local: { ...w.localStorage } })
  await wait(() => one('footer textarea') && !one('.new').disabled)
  assert.equal(all('nav .session-row').length, total - 2)
  assert.equal(current(), null)
  assert.equal(one('article'), null)
  fill(one('footer textarea'), '年假怎么请？')
  click('footer button[type=submit]')
  await wait(() => all('.question').length === 1 && !one('.new').disabled)
  assert(current() && current() !== activeId)

  // A second tab may delete the conversation while this one is in the background.
  const other = page({ session: { ...w.sessionStorage }, local: { ...w.localStorage } })
  const original = w
  w = other
  await wait(() => one('article') && !one(activeDelete)?.disabled)
  click(activeDelete)
  await wait(() => one('.delete-dialog[open]'))
  click('.confirm-delete')
  await wait(() => !one('.delete-dialog[open]') && !one('article'))
  w = original
  w.dispatchEvent(new w.Event('focus'))
  await wait(() => !one('article') && !current())

  w = page()
  await wait(() => all('.gate .link')[1])
  all('.gate .link')[1].click()
  await wait(() => one('footer select option[value=enterprise]'))
  fill(one('footer select'), 'enterprise', 'change')
  await wait(() => one('.side-row.selected')?.textContent.includes('企业实训'))
  for (const [i, [q, sum]] of [
    ['普通员工去北京住5晚，每晚600元', '2500 元'],
    ['如果我是经理呢？', '3000 元'],
    ['再住两晚', '4200 元'],
  ].entries()) {
    await wait(() => !one('.new').disabled)
    fill(one('footer textarea'), q)
    click('footer button[type=submit]')
    await wait(() => all('.estimate')[i]?.textContent.includes(sum))
  }
  await wait(() => !one('.new').disabled)
  all('.estimate button')[2].click()
  await wait(() => one('footer textarea').value.includes('7晚'))
  click('[aria-label="展示模式"]')
  await wait(() => one('.shell.present'))
  w.dispatchEvent(new w.KeyboardEvent('keydown', {key:'Escape'}))
  await wait(() => !one('.shell.present'))
})
