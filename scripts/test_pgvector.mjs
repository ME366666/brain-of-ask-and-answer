// 临时内存库仅绑定回环地址，进程结束后释放所有测试数据。
import { createRequire } from 'node:module'
import { resolve } from 'node:path'
import { readFileSync } from 'node:fs'
import { spawn } from 'node:child_process'
import { once } from 'node:events'

const load = createRequire(resolve('data/pgtest/package.json'))
const { PGlite } = load('@electric-sql/pglite')
const { vector } = load('@electric-sql/pglite-pgvector')
const { PGLiteSocketServer } = load('@electric-sql/pglite-socket')
const db = await PGlite.create({ extensions: { vector } })
await db.exec(readFileSync('infra/02_bge.sql', 'utf8'))
const server = new PGLiteSocketServer({db, host: '127.0.0.1', port: 25439})
await server.start()
try {
  const python = process.platform === 'win32' ? '.venv/Scripts/python.exe' : '.venv/bin/python'
  const child = spawn(python, ['-m', 'pytest', '-q'], {
    stdio: 'inherit',
    env: {...process.env, RETRIEVAL_ENGINE: 'bge', PYTHONUTF8: '1',
          QA_TEST_PG: 'postgresql://postgres@127.0.0.1:25439/postgres?sslmode=disable'}
  })
  const [code] = await once(child, 'exit')
  process.exitCode = code ?? 1
} finally {
  await server.stop()
  await db.close()
}
