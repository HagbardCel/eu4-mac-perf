/** Behavioural integration tests for the native EU4 DSH plugin.
 *
 * A minimal fake DSH context supplies only the services the plugin consumes.
 * Tool routing is checked from the exact argv each call would spawn; session
 * sequencing and checkpointing run against a real temporary Git worktree.
 */
import assert from 'node:assert/strict'
import { execFileSync } from 'node:child_process'
import fs from 'node:fs'
import os from 'node:os'
import path from 'node:path'
import test from 'node:test'
import { setTimeout as delay } from 'node:timers/promises'

import { apply } from '../index.js'
import { mountTools } from '../tools.js'

const INFRA = path.resolve(path.dirname(new URL(import.meta.url).pathname), '../../..')
const PYTHON = process.env.EU4_DSH_PYTHON ?? '/usr/bin/python3'
const VALIDATOR = '/tmp/trusted-validator'
const VALIDATOR_COMMIT = 'a'.repeat(40)

function snapshot() {
  return { stdin: 'ignore', stdout: { text: '', lossy: false }, stderr: { text: '' } }
}

function subprocessDouble(options = {}) {
  const spawned = []
  return {
    spawned,
    service: {
      spawn(spec) {
        spawned.push(spec)
        return {
          done: Promise.resolve({ exitCode: options.exitCode ?? 0, signal: null }),
          collected: {
            stdout: { readFrom: () => ({ text: options.stdout ?? '{}', lossy: !!options.lossy, nextOffset: 0 }) },
            stderr: { readFrom: () => ({ text: options.stderr ?? '', lossy: false, nextOffset: 0 }) },
          },
          waitForExit: () => options.waitForExit ?? Promise.resolve(true),
        }
      },
    },
  }
}

function toolHarness({ stdout = '{}', exitCode = 0, lossy = false, signal } = {}) {
  const registered = new Map()
  const subprocess = subprocessDouble({ stdout, exitCode, lossy })
  const services = {
    sandboxPolicy: { resolve: () => ({ mode: 'workspace-write', workspaceRoot: '/candidate' }) },
    sandbox: { confine: async argv => ({ argv }) },
    subprocess: subprocess.service,
  }
  const disposers = []
  const ctx = {
    logger: { info() {} },
    effect: fn => disposers.push(fn()),
    get: name => services[name],
    tools: { register: definition => { registered.set(definition.name, definition); return () => {} } },
  }
  const session = {
    owns: () => true,
    open: () => true,
    signal: () => signal ?? new AbortController().signal,
    checkpoint: async () => 'b'.repeat(40),
  }
  mountTools(ctx, { python: PYTHON, infra: INFRA, workspace: '/candidate',
    validator: VALIDATOR, validatorCommit: VALIDATOR_COMMIT, session })
  return { registered, spawned: subprocess.spawned, session }
}

test('each scientific tool maps to one existing CLI contract and execution root', async () => {
  const evidence = fs.mkdtempSync(path.join(os.tmpdir(), 'eu4-evidence-'))
  process.env.EU4_EVIDENCE_ROOT = evidence
  try {
    const { registered, spawned } = toolHarness()
    const exec = { agent: {}, signal: new AbortController().signal }

    await registered.get('eu4_research').execute({
      operation: 'decompile', target: '_GfxDraw', offset: 10, limit: 4000, timeout: 60,
      out: '/tmp/research-out',
    }, exec)
    assert.deepEqual(spawned[0].argv, [PYTHON, '-E', '-s', '-B', '-m', 'tools.research',
      'decompile', '_GfxDraw', '--offset', '10', '--limit', '4000', '--timeout', '60',
      '--out', '/tmp/research-out'])
    assert.equal(spawned[0].cwd, INFRA)

    await registered.get('eu4_replay').execute({
      backend: 'metal', input: '/tmp/workload', out: '/tmp/replay-out', timeout: 30,
    }, exec)
    assert.deepEqual(spawned[1].argv, [PYTHON, '-E', '-s', '-B', '-m', 'tools.replay',
      '--backend', 'metal', '--input', '/tmp/workload', '--out', '/tmp/replay-out',
      '--timeout', '30'])
    assert.equal(spawned[1].cwd, '/candidate')

    await registered.get('eu4_compare').execute({
      reference: '/tmp/reference.bgra', actual: '/tmp/actual.bgra', width: 16, height: 1,
      reference_layout: 'BGRA8', reference_origin: 'lower_left',
      actual_layout: 'BGRA8', actual_origin: 'top_left',
    }, exec)
    assert.deepEqual(spawned[2].argv.slice(0, 4), [PYTHON, '-E', '-s', '-B'])
    assert.deepEqual(spawned[2].argv.slice(4), ['-m', 'tools.compare', '--reference',
      '/tmp/reference.bgra', '--actual', '/tmp/actual.bgra', '--width', '16', '--height', '1',
      '--reference-layout', 'BGRA8', '--reference-origin', 'lower_left',
      '--actual-layout', 'BGRA8', '--actual-origin', 'top_left'])
    assert.equal(spawned[2].cwd, INFRA)

    // Model-supplied identities must not override the launcher bindings.
    await registered.get('eu4_qualify').execute({
      case: 'synthetic-gl', candidate: '/evil', commit: 'deadbeef',
      'validator-commit': 'c'.repeat(40), out: '/tmp/model-out',
    }, exec)
    const qualify = spawned[3]
    assert.equal(qualify.cwd, VALIDATOR)
    assert.deepEqual(qualify.argv.slice(0, 6), [PYTHON, '-E', '-s', '-B', '-m', 'validation.qualify'])
    const index = name => qualify.argv.indexOf(name)
    assert.equal(qualify.argv[index('--candidate') + 1], '/candidate')
    assert.equal(qualify.argv[index('--commit') + 1], 'b'.repeat(40))
    assert.equal(qualify.argv[index('--validator-commit') + 1], VALIDATOR_COMMIT)
    assert.equal(qualify.argv[index('--case') + 1], 'synthetic-gl')
    assert.ok(qualify.argv[index('--out') + 1].startsWith(`${process.env.EU4_EVIDENCE_ROOT}/qualification/`))
    assert.ok(qualify.argv.includes('--json-summary'))
    assert.ok(!qualify.argv.includes('/tmp/model-out'))

    assert.equal(spawned[0].env.SECRET_TOKEN, undefined)
    assert.equal(spawned[3].env.JAVA_HOME, undefined)
  } finally {
    delete process.env.EU4_EVIDENCE_ROOT
    fs.rmSync(evidence, { recursive: true, force: true })
  }
})

test('a valid nonzero scientific result survives an exit code and bad output fails', async () => {
  const exec = { agent: {}, signal: new AbortController().signal }
  const different = toolHarness({ exitCode: 1, stdout: '{"exact":false,"mismatched_pixels":3}' })
  const result = await different.registered.get('eu4_compare').execute({
    reference: 'r', actual: 'a', width: 1, height: 1,
    reference_layout: 'RGBA8', reference_origin: 'top_left',
    actual_layout: 'RGBA8', actual_origin: 'top_left',
  }, exec)
  assert.deepEqual(result, { exact: false, mismatched_pixels: 3 })

  const malformed = toolHarness({ stdout: 'not json' })
  await assert.rejects(malformed.registered.get('eu4_compare').execute({
    reference: 'r', actual: 'a', width: 1, height: 1,
    reference_layout: 'RGBA8', reference_origin: 'top_left',
    actual_layout: 'RGBA8', actual_origin: 'top_left',
  }, exec), /malformed JSON/)

  const truncated = toolHarness({ lossy: true })
  await assert.rejects(truncated.registered.get('eu4_compare').execute({
    reference: 'r', actual: 'a', width: 1, height: 1,
    reference_layout: 'RGBA8', reference_origin: 'top_left',
    actual_layout: 'RGBA8', actual_origin: 'top_left',
  }, exec), /response limit/)

  const cancelled = toolHarness({ signal: AbortSignal.abort() })
  await assert.rejects(cancelled.registered.get('eu4_replay').execute({
    backend: 'gl', input: 'i', out: 'o',
  }, exec))
})

function git(cwd, ...args) {
  return execFileSync('/usr/bin/git', ['-C', cwd, ...args], {
    encoding: 'utf8', stdio: ['ignore', 'pipe', 'pipe'],
  }).trim()
}

function repository(t) {
  const scratch = fs.mkdtempSync(path.join(os.tmpdir(), 'eu4-native-session-'))
  t.after(() => fs.rmSync(scratch, { recursive: true, force: true }))
  const repo = path.join(scratch, 'trusted')
  const workspace = path.join(scratch, 'candidate')
  fs.mkdirSync(repo)
  git(repo, 'init', '-q')
  git(repo, '-c', 'user.name=Test', '-c', 'user.email=test@test', 'commit',
    '--allow-empty', '-qm', 'start')
  git(repo, 'worktree', 'add', '-qb', 'candidate', workspace)
  return { repo, workspace, gitDir: git(workspace, 'rev-parse', '--absolute-git-dir') }
}

function sessionHarness(t, { seconds = 30 } = {}) {
  if (!process.env.EU4_EVIDENCE_ROOT) {
    process.env.EU4_EVIDENCE_ROOT = fs.mkdtempSync(path.join(os.tmpdir(), 'eu4-evidence-'))
  }
  const { workspace, gitDir } = repository(t)
  const deadline = Date.now() / 1000 + seconds
  const handlers = new Map()
  const guards = []
  const disposers = []
  let mode = 'workspace-write'
  let cancelled = 0
  let finishWriter
  const services = {
    sandboxPolicy: { resolve: () => ({ mode, workspaceRoot: workspace }) },
    sandbox: { confine: async argv => ({ argv }) },
    subprocess: {
      spawn() {
        return {
          done: Promise.resolve({ exitCode: 0, signal: null }),
          collected: {},
          waitForExit: () => new Promise(resolve => { finishWriter = resolve }),
        }
      },
    },
    jobs: { list: () => [], kill() {}, wait: async () => {} },
    terminals: { list: () => [] },
  }
  const ctx = {
    logger: { info() {}, error() {} },
    effect: fn => disposers.push(fn()),
    get: name => services[name],
    tools: {
      register: () => () => {},
      guard: fn => { guards.push(fn); return () => {} },
    },
    goals: { disarm() {} },
    agents: { currentInitiator: () => undefined },
    sessions: { flush: session => handlers.get('session/flush')(session) },
    on: (name, handler) => handlers.set(name, handler),
  }
  t.after(() => { for (const dispose of disposers.reverse()) dispose?.() })
  const api = apply(ctx, {
    python: PYTHON, infra: INFRA, validator: VALIDATOR,
    validatorCommit: VALIDATOR_COMMIT,
    native: { workspace, branch: 'candidate', gitDir, deadline: String(deadline),
      stopPath: path.join(os.tmpdir(), `stop-${process.pid}`) },
  })
  return {
    ctx, api, handlers, guards, workspace,
    setMode: value => { mode = value },
    cancelled: () => cancelled,
    finishWriter: value => finishWriter?.(value),
    hasWriter: () => finishWriter !== undefined,
  }
}

function agentFor(workspace) {
  return {
    session: { id: 'native-fixture', header: { cwd: workspace }, snapshotEvents: () => [] },
    status: 'running',
    cancel: () => {},
  }
}

test('admission, writer settlement and checkpointing sequence one changed round', async t => {
  const harness = sessionHarness(t)
  const agent = agentFor(harness.workspace)
  agent.cancel = () => {}
  const enter = async () => ({ kind: 'enter' })
  const admit = harness.handlers.get('agent/pre-step')
  const end = turn => harness.handlers.get('session/event')(agent.session,
    { type: 'turn/end', data: { turn, reason: { kind: 'stop' } } })

  assert.equal((await admit({ agent, turn: 1 }, enter)).kind, 'enter')
  assert.equal(harness.guards.at(-1)({ agent, name: 'skill', arguments: {} }), undefined)
  harness.setMode('danger-full-access')
  assert.match(harness.guards.at(-1)({ agent, name: 'bash', arguments: {} }), /confined/)
  harness.setMode('workspace-write')
  assert.match(harness.guards.at(-1)({ agent, name: 'bash',
    arguments: { run_in_background: true } }), /foreground/)

  const baseline = git(harness.workspace, 'rev-parse', 'HEAD')
  const runtime = harness.ctx.get('subprocess')
  runtime.spawn({})
  assert.ok(harness.hasWriter())
  fs.mkdirSync(path.join(harness.workspace, 'renderer'), { recursive: true })
  fs.writeFileSync(path.join(harness.workspace, 'renderer', 'probe.c'), 'int probe;')
  end(1)
  const flushing = Promise.all([
    harness.handlers.get('session/flush')(agent.session),
    harness.handlers.get('session/flush')(agent.session),
  ])
  await delay(30)
  assert.equal(git(harness.workspace, 'rev-parse', 'HEAD'), baseline)
  harness.finishWriter(true)
  await flushing
  const checkpoint = git(harness.workspace, 'rev-parse', 'HEAD')
  assert.equal(git(harness.workspace, 'rev-list', '--count', `${baseline}..HEAD`), '1')
  assert.equal(git(harness.workspace, 'log', '-1', '--format=%s'), 'Candidate checkpoint: round 1')

  assert.equal((await admit({ agent, turn: 2 }, enter)).kind, 'enter')
  end(2)
  await harness.handlers.get('session/flush')(agent.session)
  assert.equal(git(harness.workspace, 'rev-parse', 'HEAD'), checkpoint)

  assert.equal((await admit({ agent, turn: 3 }, enter)).kind, 'enter')
  fs.writeFileSync(path.join(harness.workspace, 'excluded.bin'), 'refuse')
  fs.mkdirSync(path.join(harness.workspace, 'validation'), { recursive: true })
  fs.writeFileSync(path.join(harness.workspace, 'validation', 'probe.py'), '# protected')
  end(3)
  await assert.rejects(harness.handlers.get('session/flush')(agent.session),
    /outside the admitted scope/)
  assert.equal((await admit({ agent, turn: 4 }, enter)).kind, 'reject')
  assert.equal(git(harness.workspace, 'rev-parse', 'HEAD'), checkpoint)
  assert.ok(fs.existsSync(path.join(harness.workspace, 'excluded.bin')))
})

test('the fixed deadline cancels the owner and closes admission', async t => {
  const harness = sessionHarness(t, { seconds: 0.08 })
  const agent = agentFor(harness.workspace)
  let cancelled = 0
  agent.cancel = () => { cancelled += 1 }
  const enter = async () => ({ kind: 'enter' })
  const admit = harness.handlers.get('agent/pre-step')
  assert.equal((await admit({ agent, turn: 1 }, enter)).kind, 'enter')
  assert.equal((await admit({ agent: agentFor('/elsewhere'), turn: 1 }, enter)).kind, 'reject')
  await delay(140)
  assert.equal(cancelled, 1)
  assert.equal(harness.api.open(), false)
  assert.equal((await admit({ agent, turn: 2 }, enter)).kind, 'reject')
  assert.match(harness.guards.at(-1)({ agent, name: 'eu4_qualify', arguments: {} }),
    /closed admission/)
})
