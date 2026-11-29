import assert from 'node:assert/strict'
import fs from 'node:fs'
import os from 'node:os'
import path from 'node:path'
import test from 'node:test'
import { execFileSync } from 'node:child_process'
import { setTimeout as delay } from 'node:timers/promises'

import { apply } from '../lib/index.js'
import { fileURLToPath } from 'node:url'

const INFRA = fileURLToPath(new URL('../../../', import.meta.url))
const harness = () => {
  const guards = []
  return { ctx: {
    logger: { info() {}, error() {} },
    tools: { guard: fn => { guards.push(fn) } },
    goals: {},
    agents: {},
    _state: { guards },
  } }
}

test('native admission waits for one real checkpoint and rejects writes after a failure', async () => {
  const scratch = fs.mkdtempSync(path.join(os.tmpdir(), 'eu4-native-turn-'))
  const repo = path.join(scratch, 'trusted')
  const workspace = path.join(scratch, 'workspace')
  const git = (cwd, ...args) => execFileSync('/usr/bin/git', ['-C', cwd, ...args], {
    encoding: 'utf8', stdio: ['ignore', 'pipe', 'pipe'],
  }).trim()
  const disposers = []
  try {
    fs.mkdirSync(repo)
    fs.symlinkSync(path.join(INFRA, 'automation'), path.join(repo, 'automation'), 'dir')
    git(repo, 'init', '-q')
    git(repo, '-c', 'user.name=Test', '-c', 'user.email=test@test',
        'commit', '--allow-empty', '-qm', 'start')
    const baseline = git(repo, 'rev-parse', 'HEAD')
    git(repo, 'worktree', 'add', '-qb', 'candidate', workspace)
    const notes = path.join(workspace, 'analysis', 'reconstruction', '_GfxDraw')
    fs.mkdirSync(notes, { recursive: true })
    const record = path.join(notes, 'finding.md')
    fs.writeFileSync(record, 'bounded finding')
    fs.mkdirSync(path.join(workspace, 'oracle'))
    fs.writeFileSync(path.join(workspace, 'oracle', 'fixture.json'), '{}')
    fs.mkdirSync(path.join(workspace, 'automation'))
    fs.writeFileSync(path.join(workspace, 'automation', 'scientific_probe.py'), '')
    fs.mkdirSync(path.join(workspace, 'renderer', 'gl'), { recursive: true })
    fs.writeFileSync(path.join(workspace, 'renderer', 'gl', 'CMakeLists.txt'), 'project(probe)')
    const handlers = new Map()
    const { ctx } = harness([])
    let mode = 'workspace-write'
    let active = true
    const jobs = {
      list: () => active ? [{ id: 'foreground-timeout' }] : [],
      kill: () => {},
      wait: async () => { active = false },
    }
    let finishShell
    const runtime = { spawn: () => ({
      waitForExit: () => new Promise(resolve => { finishShell = resolve }),
    }) }
    ctx.get = name => name === 'sandboxPolicy' ? {
      resolve: () => ({ mode, workspaceRoot: workspace }),
    } : { jobs, subprocess: runtime }[name]
    ctx.on = (name, handler) => handlers.set(name, handler)
    ctx.effect = (fn) => { disposers.push(fn()) }
    ctx.sessions = { flush: (session) => handlers.get('session/flush')(session) }
    const session = { id: 'native-fixture', header: { cwd: workspace }, snapshotEvents: () => [] }
    const agent = { session }
    apply(ctx, { infra: repo, python: process.env.EU4_DSH_PYTHON || '/usr/bin/python3',
      native: { workspace, branch: 'refs/heads/candidate', deadline: Date.now() / 1000 + 30 } })
    const enter = async () => ({ kind: 'enter' })
    const admit = handlers.get('agent/pre-step')
    const end = (turn) => handlers.get('session/event')(session, { type: 'turn/end',
      data: { turn, reason: { kind: 'stop' } } })
    assert.equal((await admit({ agent, turn: 1 }, enter)).kind, 'enter')
    assert.equal(ctx._state.guards.at(-1)({ agent, name: 'skill' }), undefined)
    mode = 'danger-full-access'
    assert.match(ctx._state.guards.at(-1)({ agent, name: 'bash' }), /confined/)
    mode = 'workspace-write'
    assert.match(ctx._state.guards.at(-1)({ agent, name: 'bash', arguments: { run_in_background: true } }), /foreground/)
    assert.equal(ctx._state.guards.at(-1)({ agent, name: 'eu4_qualify' }), undefined)
    assert.equal(ctx._state.guards.at(-1)({ agent, name: 'eu4_case_inspect' }), undefined)
    assert.equal(ctx._state.guards.at(-1)({ agent, name: 'eu4_diff_inspect' }), undefined)
    runtime.spawn({})
    assert.equal((await admit({ agent, turn: 1 }, enter)).kind, 'enter')
    end(1)
    const flush = Promise.all([ctx.sessions.flush(session), ctx.sessions.flush(session)])
    await delay(30)
    assert.equal(git(workspace, 'rev-parse', 'HEAD'), baseline)
    finishShell(true)
    await flush
    assert.equal(active, false)
    const checkpoint = git(workspace, 'rev-parse', 'HEAD')
    assert.notEqual(checkpoint, baseline)
    assert.equal(git(workspace, 'rev-list', '--count', `${baseline}..HEAD`), '1')
    assert.equal((await admit({ agent, turn: 2 }, enter)).kind, 'enter')
    end(2)
    await ctx.sessions.flush(session)
    assert.equal(git(workspace, 'rev-parse', 'HEAD'), checkpoint)
    assert.equal((await admit({ agent, turn: 3 }, enter)).kind, 'enter')
    fs.writeFileSync(path.join(workspace, 'excluded.bin'), 'refuse')
    fs.writeFileSync(path.join(workspace, 'automation', 'gfx_revision.py'), '# protected')
    fs.mkdirSync(path.join(workspace, 'renderer', 'build'))
    fs.writeFileSync(path.join(workspace, 'renderer', 'build', 'generated.cmake'), '# generated')
    end(3)
    await assert.rejects(ctx.sessions.flush(session),
      /path excluded[\s\S]*outside allowlist[\s\S]*frozen path modified/)
    assert.equal((await admit({ agent, turn: 4 }, enter)).kind, 'reject')
    assert.equal(git(workspace, 'rev-parse', 'HEAD'), checkpoint)
  } finally {
    for (const dispose of disposers.reverse()) dispose?.()
    fs.rmSync(scratch, { recursive: true, force: true })
  }
})

test('persisted expiry rejects old windows and cancels and closes admission at the deadline', async () => {
  const handlers = new Map()
  const { ctx } = harness([])
  let cancelled = 0
  const disposers = []
  ctx.get = name => name === 'subprocess' ? { spawn() {} } : undefined
  ctx.on = (name, handler) => handlers.set(name, handler)
  ctx.effect = (fn) => { disposers.push(fn()) }
  ctx.goals.disarm = () => {}
  const session = { header: { cwd: '/test-worktree' }, snapshotEvents: () => [] }
  const agent = { session, status: 'running', cancel: () => { cancelled++ } }
  const native = { workspace: '/test-worktree', branch: 'refs/heads/candidate',
    deadline: Date.now() / 1000 + 0.07 }
  try {
    apply(ctx, { native, infra: INFRA, python: "/usr/bin/python3" })
    const admit = handlers.get('agent/pre-step')
    const enter = async () => ({ kind: 'enter' })
    assert.equal((await admit({ agent, turn: 1 }, enter)).kind, 'enter')
    assert.equal((await admit({ agent: { session: { ...session } }, turn: 1 }, enter)).kind, 'reject')
    await delay(90)
    assert.equal(cancelled, 1)
    assert.equal((await admit({ agent, turn: 1 }, enter)).kind, 'reject')
    apply(ctx, { native, infra: INFRA, python: "/usr/bin/python3" })
    assert.equal((await handlers.get('agent/pre-step')({ agent, turn: 1 }, enter)).kind, 'reject')
    apply(ctx, { infra: INFRA, python: "/usr/bin/python3", native: { ...native, deadline: Date.now() / 1000 + 30 } })
    handlers.get('session/event')(session, { type: 'turn/end', data: {
      turn: 1, reason: { kind: 'aborted', reason: { kind: 'user' } },
    } })
    assert.equal((await handlers.get('agent/pre-step')({ agent, turn: 2 }, enter)).kind, 'reject')
    apply(ctx, { infra: INFRA, python: "/usr/bin/python3", native: { ...native, deadline: Date.now() / 1000 + 30 } })
    ctx.agents.currentInitiator = () => undefined
    handlers.get('goal/changed')({ agent, change: { operation: 'pause' } })
    assert.equal((await handlers.get('agent/pre-step')({ agent, turn: 1 }, enter)).kind, 'reject')
  } finally {
    for (const dispose of disposers.reverse()) dispose?.()
  }
})
