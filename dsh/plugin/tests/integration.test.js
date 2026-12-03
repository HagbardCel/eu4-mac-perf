/** Native tool routing, result admission, checkpoint sequencing and closure. */
import assert from 'node:assert/strict'
import { execFileSync } from 'node:child_process'
import fs from 'node:fs'
import os from 'node:os'
import path from 'node:path'
import test from 'node:test'
import { setTimeout as delay } from 'node:timers/promises'

import { apply } from '../index.js'
import { checkpoint } from '../session.js'
import { mountTools } from '../tools.js'

const INFRA = path.resolve(path.dirname(new URL(import.meta.url).pathname), '../../..')
const PYTHON = process.env.EU4_DSH_PYTHON ?? '/usr/bin/python3'
const WORKSPACE = '/candidate', VALIDATOR = '/validator'
const COMMIT = 'a'.repeat(40), SETTLED = 'b'.repeat(40)
const p = relative => path.resolve(WORKSPACE, relative)

function env(t, values) {
  const previous = {}
  for (const [key, value] of Object.entries(values)) {
    previous[key] = process.env[key]
    process.env[key] = value
  }
  t.after(() => Object.entries(previous).forEach(([key, value]) => {
    if (value === undefined) delete process.env[key]
    else process.env[key] = value
  }))
}

function toolHarness(t, options = {}) {
  const evidence = fs.mkdtempSync(path.join(os.tmpdir(), 'eu4-evidence-'))
  t.after(() => fs.rmSync(evidence, { recursive: true, force: true }))
  env(t, { EU4_EVIDENCE_ROOT: evidence, EU4_QUALIFY_PATH: '/usr/bin:/bin',
    EU4_QUALIFY_HOME: '/tmp', EU4_QUALIFY_TMPDIR: '/tmp' })
  const mounted = new Map(), spawned = [], confined = []
  const services = {
    sandboxPolicy: { resolve: () => ({ mode: 'workspace-write', workspaceRoot: WORKSPACE }) },
    sandbox: { confine: async argv => { confined.push(argv); return { argv } } },
    subprocess: { spawn(spec) {
      spawned.push(spec)
      return { done: Promise.resolve({ exitCode: options.exitCode ?? 0, signal: options.signal ?? null }),
        collected: { stdout: { readFrom: () => ({ text: options.stdout ?? '{}', lossy: !!options.lossy }) },
          stderr: { readFrom: () => ({ text: options.stderr ?? '', lossy: false }) } },
        waitForExit: () => Promise.resolve(true) }
    } },
  }
  const ctx = { logger: { info() {} }, effect: fn => fn(), get: name => services[name],
    tools: { register: definition => { mounted.set(definition.name, definition); return () => {} } } }
  const session = { owns: () => true, open: () => true,
    signal: () => options.signal === 'ABORTED' ? AbortSignal.abort() : new AbortController().signal,
    qualificationTarget: async () => SETTLED }
  mountTools(ctx, { python: PYTHON, infra: INFRA, workspace: WORKSPACE,
    validator: VALIDATOR, validatorCommit: COMMIT, session })
  return { spawned, confined, evidence, execute: (name, args) => mounted.get(name).execute(args,
    { agent: {}, signal: new AbortController().signal }) }
}

const COMPARE = { reference: 'evidence/ref.bgra', actual: '.build/result.bgra', width: 16,
  height: 1, reference_layout: 'BGRA8', reference_origin: 'lower_left',
  actual_layout: 'BGRA8', actual_origin: 'top_left' }

test('the four tools route to one module at the correct root', async t => {
  for (const [name, args, module, cwd, expected] of [
    ['eu4_research', { operation: 'decompile', target: 'f', offset: 1, limit: 2, timeout: 3, out: 'out/r' },
      'tools.research', INFRA, ['decompile', 'f', '--offset', '1', '--limit', '2', '--timeout', '3', '--out', p('out/r')]],
    ['eu4_replay', { backend: 'metal', input: 'in', out: '.build/out', program: '.build/prog', timeout: 4 },
      'tools.replay', WORKSPACE, ['--backend', 'metal', '--input', p('in'), '--out', p('.build/out'),
        '--program', p('.build/prog'), '--timeout', '4']],
    ['eu4_compare', COMPARE, 'tools.compare', INFRA, ['--reference', p(COMPARE.reference),
      '--actual', p(COMPARE.actual), '--width', '16', '--height', '1', '--reference-layout', 'BGRA8',
      '--reference-origin', 'lower_left', '--actual-layout', 'BGRA8', '--actual-origin', 'top_left']],
  ]) {
    process.env.G1_SENTINEL = 'leak'
    const harness = toolHarness(t, { stdout: '{"status":"present"}' })
    try { await harness.execute(name, args) } finally { delete process.env.G1_SENTINEL }
    const spawn = harness.spawned[0]
    assert.deepEqual(spawn.argv.slice(0, 6), [PYTHON, '-E', '-s', '-B', '-m', module])
    assert.deepEqual(spawn.argv.slice(6), expected)
    assert.equal(spawn.cwd, cwd)
    assert.equal(spawn.env.G1_SENTINEL, undefined)
    assert.equal(harness.confined.length, 1)
  }
  process.env.JAVA_HOME = '/java'
  const harness = toolHarness(t, { stdout: '{"verdict":"pass"}' })
  const result = await harness.execute('eu4_qualify', { case: 'synthetic-gl',
    candidate: '/evil', commit: 'deadbeef', validator_commit: 'c'.repeat(40), out: '/tmp/x' })
  delete process.env.JAVA_HOME
  const argv = harness.spawned[0].argv
  const value = flag => argv[argv.indexOf(flag) + 1]
  assert.deepEqual(argv.slice(0, 6), [PYTHON, '-E', '-s', '-B', '-m', 'validation.qualify'])
  assert.deepEqual([value('--candidate'), value('--commit'), value('--validator-commit'), value('--case')],
    [WORKSPACE, SETTLED, COMMIT, 'synthetic-gl'])
  assert.ok(argv.includes('--json-summary'))
  assert.ok(value('--out').startsWith(`${harness.evidence}/qualification/`))
  assert.equal(harness.spawned[0].cwd, VALIDATOR)
  assert.equal(harness.confined.length, 0)
  assert.equal(harness.spawned[0].env.JAVA_HOME, undefined)
  assert.equal(result.report, path.join(value('--out'), 'qualification.json'))
})

test('scientific results survive disagreement but not malformed execution', async t => {
  for (const [options, error] of [
    [{ stdout: '{"exact":false}', exitCode: 1 }, undefined],
    [{ stdout: '{' }, /malformed JSON/],
    [{ lossy: true }, /response limit/],
    [{ stdout: '{"a":1}', exitCode: 2 }, /unexpected status/],
    [{ stdout: '[1]' }, /non-object/],
    [{ signal: 'SIGTERM' }, /interrupted/],
  ]) {
    const harness = toolHarness(t, options)
    if (error) await assert.rejects(harness.execute('eu4_compare', COMPARE), error)
    else assert.deepEqual(await harness.execute('eu4_compare', COMPARE), JSON.parse(options.stdout))
  }
  const cancelled = toolHarness(t, { signal: 'ABORTED' })
  await assert.rejects(cancelled.execute('eu4_compare', COMPARE))
  assert.equal(cancelled.spawned.length, 0)
})

test('activation requires the bounded session services', t => {
  env(t, { EU4_EVIDENCE_ROOT: os.tmpdir(), EU4_QUALIFY_PATH: '/usr/bin:/bin',
    EU4_QUALIFY_HOME: '/tmp', EU4_QUALIFY_TMPDIR: '/tmp' })
  const services = { subprocess: {}, sandbox: {}, sandboxPolicy: {}, jobs: undefined }
  const config = { python: PYTHON, infra: INFRA, validator: VALIDATOR, validatorCommit: COMMIT,
    native: { workspace: WORKSPACE, branch: 'candidate', gitDir: '/git', head: 'a'.repeat(40),
      deadline: String(Date.now() / 1000 + 30), stopPath: '/tmp/stop' } }
  assert.throws(() => apply({ get: name => services[name], effect: () => () => {} }, config),
    /requires the jobs service/)
})

function git(cwd, ...args) {
  return execFileSync('/usr/bin/git', ['-C', cwd, ...args],
    { encoding: 'utf8', stdio: ['ignore', 'pipe', 'pipe'] }).trim()
}

function repository(t) {
  const scratch = fs.mkdtempSync(path.join(os.tmpdir(), 'eu4-session-'))
  t.after(() => fs.rmSync(scratch, { recursive: true, force: true }))
  const repo = path.join(scratch, 'repo'), workspace = path.join(scratch, 'candidate')
  fs.mkdirSync(repo)
  git(repo, 'init', '-q')
  git(repo, '-c', 'user.name=T', '-c', 'user.email=t@t', 'commit', '--allow-empty', '-qm', 'start')
  git(repo, 'worktree', 'add', '-qb', 'candidate', workspace)
  const gitDir = git(workspace, 'rev-parse', '--absolute-git-dir')
  const head = git(workspace, 'rev-parse', 'HEAD')
  return { workspace, gitDir, head, config: { workspace, branch: 'candidate', gitDir, head } }
}

function agentFor(workspace, cancel = () => {}) {
  return { session: { id: 'fixture', header: { cwd: workspace }, snapshotEvents: () => [] },
    status: 'running', cancel }
}

function sessionHarness(t, { seconds = 30 } = {}) {
  const repo = repository(t)
  const disposers = [], handlers = new Map(), guards = [], waits = [], spawned = []
  let disarmed = 0, cancelled = 0
  const services = {
    sandboxPolicy: { resolve: () => ({ mode: 'workspace-write', workspaceRoot: repo.workspace }) },
    sandbox: { confine: async argv => ({ argv }) },
    subprocess: { spawn(spec) {
      spawned.push(spec)
      let finish
      const exit = new Promise(resolve => { finish = resolve })
      waits.push(() => finish(true))
      return { done: Promise.resolve({ exitCode: 0, signal: null }), collected: {},
        waitForExit: () => { spec.called = (spec.called ?? 0) + 1; return exit } }
    } },
    jobs: { list: () => [], kill() {}, wait: async () => {} },
    terminals: { list: () => [] },
  }
  const ctx = { logger: { info() {}, error() {} }, effect: fn => { disposers.push(fn()) },
    get: name => services[name],
    tools: { register: () => () => {}, guard: fn => { guards.push(fn); return () => {} } },
    goals: { disarm: () => { disarmed += 1 } }, agents: { currentInitiator: () => undefined },
    sessions: { flush: session => handlers.get('session/flush')(session) },
    on: (name, handler) => handlers.set(name, handler) }
  env(t, { EU4_EVIDENCE_ROOT: fs.mkdtempSync(path.join(os.tmpdir(), 'eu4-evidence-')),
    EU4_QUALIFY_PATH: '/usr/bin:/bin', EU4_QUALIFY_HOME: '/tmp', EU4_QUALIFY_TMPDIR: '/tmp' })
  t.after(() => { for (const dispose of disposers.reverse()) dispose?.() })
  const api = apply(ctx, { python: PYTHON, infra: INFRA, validator: VALIDATOR, validatorCommit: COMMIT,
    native: { workspace: repo.workspace, branch: 'candidate', gitDir: repo.gitDir, head: repo.head,
      deadline: String(Date.now() / 1000 + seconds), stopPath: path.join(os.tmpdir(), `stop-${Math.random()}`) } })
  return { ...repo, api, handlers, guards, waits, spawned, runtime: services.subprocess,
    disarmed: () => disarmed, cancelled: () => cancelled, cancel: () => { cancelled += 1 },
    finishWriters: () => waits.forEach(finish => finish()) }
}

test('one changed round checkpoints once after writers settle', async t => {
  const h = sessionHarness(t)
  const agent = agentFor(h.workspace, h.cancel)
  const enter = async () => ({ kind: 'enter' })
  const admit = h.handlers.get('agent/pre-step')
  const end = turn => h.handlers.get('session/event')(agent.session,
    { type: 'turn/end', data: { turn, reason: { kind: 'stop' } } })
  assert.equal((await admit({ agent, turn: 1 }, enter)).kind, 'enter')
  assert.equal((await admit({ agent: agentFor(h.workspace), turn: 1 }, enter)).kind, 'reject')
  assert.equal(h.guards.at(-1)({ agent, name: 'skill', arguments: {} }), undefined)
  const baseline = git(h.workspace, 'rev-parse', 'HEAD')
  h.runtime.spawn({})
  fs.mkdirSync(path.join(h.workspace, 'renderer'), { recursive: true })
  fs.writeFileSync(path.join(h.workspace, 'renderer', 'probe.c'), 'int probe;')
  end(1)
  const flushing = Promise.all([h.handlers.get('session/flush')(agent.session),
    h.handlers.get('session/flush')(agent.session)])
  await delay(20)
  assert.equal(git(h.workspace, 'rev-parse', 'HEAD'), baseline)
  h.finishWriters()
  await flushing
  assert.equal(git(h.workspace, 'rev-list', '--count', `${baseline}..HEAD`), '1')
  assert.equal(h.spawned[0].called, 1)
  const checkpointed = git(h.workspace, 'rev-parse', 'HEAD')
  assert.equal((await admit({ agent, turn: 2 }, enter)).kind, 'enter')
  end(2)
  await h.handlers.get('session/flush')(agent.session)
  assert.equal(git(h.workspace, 'rev-parse', 'HEAD'), checkpointed)
  assert.equal((await admit({ agent, turn: 3 }, enter)).kind, 'enter')
  fs.writeFileSync(path.join(h.workspace, 'excluded.bin'), 'refuse')
  end(3)
  await assert.rejects(h.handlers.get('session/flush')(agent.session), /outside the admitted scope/)
  assert.equal((await admit({ agent, turn: 4 }, enter)).kind, 'reject')
  assert.equal(git(h.workspace, 'rev-parse', 'HEAD'), checkpointed)
  assert.ok(fs.existsSync(path.join(h.workspace, 'excluded.bin')))
})

test('checkpoint admission refuses outside paths, dangling links and gitlinks', async t => {
  const repo = repository(t)
  const write = (relative, value) => {
    const target = path.join(repo.workspace, relative)
    fs.mkdirSync(path.dirname(target), { recursive: true })
    fs.writeFileSync(target, value)
  }
  write('docs/readme.md', 'outside')
  await assert.rejects(checkpoint(repo.config, 'probe', repo.head), /outside the admitted scope/)
  fs.rmSync(path.join(repo.workspace, 'docs'), { recursive: true })
  fs.mkdirSync(path.join(repo.workspace, 'renderer'))
  fs.symlinkSync('/missing-target', path.join(repo.workspace, 'renderer', 'link'))
  await assert.rejects(checkpoint(repo.config, 'probe', repo.head), /symlink/)
  fs.rmSync(path.join(repo.workspace, 'renderer', 'link'))
  const nested = path.join(repo.workspace, 'renderer', 'sub')
  fs.mkdirSync(nested); git(nested, 'init', '-q')
  fs.writeFileSync(path.join(nested, 'file'), 'nested')
  git(nested, 'add', '.'); git(nested, '-c', 'user.name=T', '-c', 'user.email=t@t', 'commit', '-qm', 'nested')
  await assert.rejects(checkpoint(repo.config, 'probe', repo.head), /staged symlink or gitlink/)
  fs.rmSync(nested, { recursive: true, force: true })
  git(repo.workspace, '-c', 'user.name=T', '-c', 'user.email=t@t', 'commit', '--allow-empty', '-qm', 'unexpected')
  await assert.rejects(checkpoint(repo.config, 'probe', repo.head), /branch-history change/)
})

test('qualification consumes only the last settled clean checkpoint', async t => {
  const h = sessionHarness(t)
  assert.equal(await h.api.qualificationTarget(), h.head)
  fs.writeFileSync(path.join(h.workspace, 'uncommitted.txt'), 'x')
  await assert.rejects(h.api.qualificationTarget(), /clean candidate worktree/)
  fs.rmSync(path.join(h.workspace, 'uncommitted.txt'))
  git(h.workspace, '-c', 'user.name=T', '-c', 'user.email=t@t', 'commit', '--allow-empty', '-qm', 'shell')
  await assert.rejects(h.api.qualificationTarget(), /last settled checkpoint/)
})

test('deadline and operator cancellation close admission through one settlement', async t => {
  for (const trigger of ['deadline', 'operator']) {
    const h = sessionHarness(t, { seconds: trigger === 'deadline' ? 0.06 : 30 })
    let cancelled
    const cancelledPromise = new Promise(resolve => { cancelled = resolve })
    const agent = agentFor(h.workspace, () => { h.cancel(); cancelled() })
    const enter = async () => ({ kind: 'enter' })
    const admit = h.handlers.get('agent/pre-step')
    assert.equal((await admit({ agent, turn: 1 }, enter)).kind, 'enter')
    h.runtime.spawn({})
    if (trigger === 'deadline') await cancelledPromise
    else h.handlers.get('session/event')(agent.session,
      { type: 'turn/end', data: { turn: 1, reason: { kind: 'aborted', reason: { kind: 'user' } } } })
    h.finishWriters()
    await delay(20)
    assert.equal(h.spawned[0].signal.aborted, true)
    assert.equal(h.disarmed(), 1)
    assert.equal(h.cancelled(), trigger === 'deadline' ? 1 : 0)
    assert.equal(h.api.open(), false)
    assert.equal((await admit({ agent, turn: 2 }, enter)).kind, 'reject')
    assert.match(h.guards.at(-1)({ agent, name: 'eu4_qualify', arguments: {} }), /closed admission/)
    assert.equal((await admit({ agent: agentFor(h.workspace), turn: 1 }, enter)).kind, 'reject')
  }
})
