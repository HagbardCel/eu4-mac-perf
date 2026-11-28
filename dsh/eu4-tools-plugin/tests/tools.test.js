// Unit tests use a fake cordis context and an injected runner: no Python, no EU4.
import assert from 'node:assert/strict'
import fs from 'node:fs'
import path from 'node:path'
import os from 'node:os'
import { fileURLToPath } from 'node:url'
import { test } from 'node:test'
import { setTimeout as delay } from 'node:timers/promises'

import { apply, definitions, name, inject, TOOL_NAMES } from '../lib/index.js'
import { buildArgs, resolvePython, runTool, sanitizedEnv } from '../lib/bridge.js'

function fakeContext() {
  const registered = []
  return {
    registered,
    tools: {
      register(definition) {
        registered.push(definition)
        return () => {}
      },
    },
    effect(callback) {
      return callback()
    },
    logger: { info() {}, warn() {} },
  }
}

test('mounts exactly the eight logical tools with typed schemas', () => {
  const ctx = fakeContext()
  apply(ctx, { runner: async () => ({ ok: true }) })
  assert.equal(name, 'eu4-tools')
  assert.deepEqual(inject, ['tools'])
  assert.deepEqual(ctx.registered.map((tool) => tool.name), [...TOOL_NAMES])
  for (const tool of ctx.registered) {
    assert.equal(tool.parameters.type, 'object')
    assert.ok(Array.isArray(tool.parameters.required))
    assert.equal(tool.output.schema.type, 'object')
    assert.equal(typeof tool.output.render, 'function')
  }
  const re = ctx.registered[0]
  assert.ok(re.parameters.properties.op.enum.includes('resolve'))
  assert.deepEqual(re.parameters.required, ['op'])
  const research = ctx.registered.find((tool) => tool.name === 'eu4_research')
  assert.deepEqual(research.parameters.properties.op.enum,
    ['status', 'resolve', 'function', 'xrefs'])
  assert.deepEqual(research.parameters.required, ['op'])
  assert.deepEqual(Object.keys(research.parameters.properties).sort(), [
    'baseline_revision', 'callsite_offset', 'decompile_offset',
    'incoming_offset', 'limit', 'max_bytes', 'op', 'outgoing_offset',
    'static_offset', 'target', 'view',
  ])
  assert.match(research.description, /sealed renderer snapshot/)
  const replay = ctx.registered.find((tool) => tool.name === 'eu4_replay')
  assert.deepEqual(replay.parameters.properties.op.enum,
    ['case', 'frame', 'independent', 'sequence', 'diagnose', 'verify', 'qualify'])
  assert.equal(replay.parameters.properties.frame_dirs.type, 'array')
})

test('execute passes the typed object to the shared runner', async () => {
  const seen = []
  const ctx = fakeContext()
  apply(ctx, { runner: async (tool, args) => { seen.push([tool, args]); return { ok: true } } })
  await ctx.registered[0].execute({ op: 'resolve', target: 'SShaderOpenGL', limit: 2 })
  await ctx.registered.find((tool) => tool.name === 'eu4_research')
    .execute({ op: 'function', target: '0x15ecce2', view: 'static' })
  assert.deepEqual(seen, [
    ['eu4_re_query', { op: 'resolve', target: 'SShaderOpenGL', limit: 2 }],
    ['eu4_research', { op: 'function', target: '0x15ecce2', view: 'static' }],
  ])
})

test('runner errors become a structured envelope, not a crash', async () => {
  const ctx = fakeContext()
  apply(ctx, { runner: async () => { throw new Error('boom') } })
  const value = await ctx.registered[0].execute({ op: 'provenance' })
  assert.equal(value.ok, false)
  assert.equal(value.status, 'error')
  assert.match(value.reason, /boom/)
})

test('argument mapping covers each tool', () => {
  assert.deepEqual(buildArgs('eu4_re_query', { op: 'function', target: '0x2000' }),
    ['eu4_re_query', 'function', '0x2000'])
  assert.deepEqual(buildArgs('eu4_research', {
    op: 'function', target: '0x15ecce2', view: 'static', limit: 2,
    static_offset: 4, decompile_offset: 8, baseline_revision: 'auto-v1',
    max_bytes: 4096,
  }), ['eu4_research', 'function', '0x15ecce2', '--view', 'static',
    '--static-offset', '4', '--decompile-offset', '8', '--limit', '2',
    '--baseline-revision', 'auto-v1', '--max-bytes', '4096'])
  assert.deepEqual(buildArgs('eu4_research', {
    op: 'xrefs', target: '0x15ecce2', incoming_offset: 1, outgoing_offset: 2,
    callsite_offset: 3,
  }), ['eu4_research', 'xrefs', '0x15ecce2', '--incoming-offset', '1',
    '--outgoing-offset', '2', '--callsite-offset', '3'])
  assert.deepEqual(buildArgs('eu4_research', { op: 'resolve', target: 'BuildGLSL', limit: 3 }),
    ['eu4_research', 'resolve', 'BuildGLSL', '--limit', '3'])
  assert.deepEqual(buildArgs('eu4_research', { op: 'status' }),
    ['eu4_research', 'status'])
  assert.throws(() => buildArgs('eu4_research', {}), /requires op/)
  assert.throws(() => buildArgs('eu4_research', { op: 'shell' }), /requires op/)
  assert.throws(() => buildArgs('eu4_research', { op: 'function' }), /requires a target/)
  assert.deepEqual(buildArgs('eu4_session', { op: 'inspect', run: '/r' }),
    ['eu4_session', 'inspect', '--run', '/r'])
  assert.deepEqual(buildArgs('eu4_session', { op: 'lease', executable: '/bin/true' }),
    ['eu4_session', 'lease', '--executable', '/bin/true'])
  assert.deepEqual(buildArgs('eu4_session', {
    op: 'list', include_history: true, limit: 5, offset: 2,
  }), ['eu4_session', 'list', '--include-history', '--limit', '5', '--offset', '2'])
  assert.deepEqual(buildArgs('eu4_session', {
    op: 'discover', evidence_root: '/e', query: 'a6', classification: 'incomplete',
  }), ['eu4_session', 'discover', '--evidence-root', '/e', '--query', 'a6',
    '--classification', 'incomplete'])
  assert.deepEqual(buildArgs('eu4_capture', { op: 'request', run: '/r', role: 'candidate', frames: [4, 5] }),
    ['eu4_capture', 'request', '--run', '/r', '--role', 'candidate', '--frame', '4', '--frame', '5'])
  assert.deepEqual(buildArgs('eu4_capture', {
    op: 'frames', run: '/r', frames: [74], around: 1, limit: 2, full: true,
  }), ['eu4_capture', 'frames', '--run', '/r', '--frame', '74',
    '--around', '1', '--limit', '2', '--full'])
  const diff = buildArgs('eu4_diff_run', { scenario: 's.json', run_root: '/r', ledger: '/l', mode: 'lockstep' })
  assert.deepEqual(diff, ['eu4_diff_run', '--scenario', 's.json', '--run-root', '/r', '--ledger', '/l', '--mode', 'lockstep'])
  const staggered = buildArgs('eu4_diff_run', { scenario: 's.json', run_root: '/r', ledger: '/l', staggered: true, stagger_wait: 120 })
  assert.ok(staggered.includes('--staggered'))
  assert.deepEqual(staggered.slice(-2), ['--stagger-wait', '120'])
  assert.deepEqual(buildArgs('eu4_diff_inspect', { run: '/r', build_case: true }),
    ['eu4_diff_inspect', '--run', '/r', '--build-case'])
  assert.deepEqual(buildArgs('eu4_diff_inspect', {
    run: '/r', temporal: true, reference_frame: 74, candidate_frame: 75,
    temporal_window: 2, full: true,
  }), ['eu4_diff_inspect', '--run', '/r', '--full', '--temporal',
    '--reference-frame', '74', '--candidate-frame', '75',
    '--temporal-window', '2'])
  assert.deepEqual(buildArgs('eu4_replay', { op: 'case', case: '/c' }),
    ['eu4_replay', 'case', '--case', '/c'])
  assert.deepEqual(buildArgs('eu4_replay', { op: 'verify', case: '/c' }),
    ['eu4_replay', 'verify', '--case', '/c'])
  assert.deepEqual(buildArgs('eu4_replay', {
    op: 'independent', frame: '/f', replay_out: '/o', policy: '/p', rationale: '/r',
  }), ['eu4_replay', 'independent', '--frame', '/f', '--replay-out', '/o',
    '--policy', '/p', '--rationale', '/r'])
  assert.deepEqual(buildArgs('eu4_replay', {
    op: 'sequence', frame_dirs: ['/f1', '/f2'], shaders: '/s', replay_out: '/o',
    max_frames: 2, max_bytes: 4096, case_max_bytes: 8192, max_seconds: 30,
    frame_timeout: 10, timeout: 60, continue_on_difference: true,
    package_dir: '/case',
  }), ['eu4_replay', 'sequence', '--frame-dir', '/f1', '--frame-dir', '/f2',
    '--shaders', '/s', '--replay-out', '/o', '--max-frames', '2',
    '--max-bytes', '4096', '--case-max-bytes', '8192', '--max-seconds', '30',
    '--frame-timeout', '10', '--timeout', '60', '--continue-on-difference',
    '--package-dir', '/case'])
  assert.deepEqual(buildArgs('eu4_replay', {
    op: 'diagnose', frame: '/f', metal: '/m', shaders: '/s', replay_out: '/o',
    policy: '/p', require_seal: true,
  }), ['eu4_replay', 'diagnose', '--frame', '/f', '--metal', '/m',
    '--shaders', '/s', '--replay-out', '/o', '--policy', '/p',
    '--require-seal'])
  assert.deepEqual(buildArgs('eu4_capture', { op: 'graph', frame_dir: '/f' }),
    ['eu4_capture', 'graph', '--frame-dir', '/f'])
  assert.deepEqual(buildArgs('eu4_capture', { op: 'gl-control', run: '/r' }),
    ['eu4_capture', 'gl-control', '--run', '/r'])
  assert.deepEqual(buildArgs('eu4_replay', {
    op: 'independent', frame: '/f', shaders: '/s', replay_out: '/o',
    disable_render_target_vflip: true, sampler_shift: -1, sampler_shift_min: 7,
  }), ['eu4_replay', 'independent', '--frame', '/f', '--shaders', '/s',
    '--replay-out', '/o', '--disable-render-target-vflip',
    '--sampler-shift', '-1', '--sampler-shift-min', '7'])
  assert.deepEqual(buildArgs('eu4_replay', {
    op: 'independent', frame: '/f', replay_out: '/o', full: true,
  }), ['eu4_replay', 'independent', '--frame', '/f', '--replay-out', '/o',
    '--full'])
  assert.deepEqual(buildArgs('eu4_case_inspect', { case: '/c' }),
    ['eu4_case_inspect', '--case', '/c'])
  assert.deepEqual(buildArgs('eu4_case_inspect', {
    case: '/c', event: 1, pixel: '129,4', frame: 2,
    metal: '/m', shaders: '/s', full: true,
  }), ['eu4_case_inspect', '--case', '/c', '--event', '1',
    '--pixel', '129,4', '--frame', '2', '--metal', '/m',
    '--shaders', '/s', '--full'])
})

test('environment is allowlisted', () => {
  const env = sanitizedEnv({
    PATH: '/bin', SECRET: 'x', EU4_RE_INDEX: '/i',
    EU4_EVIDENCE_ROOT: '/evidence', UNRELATED: 'drop',
  }, { EXTRA: '1' })
  assert.equal(env.PATH, '/bin')
  assert.equal(env.EU4_RE_INDEX, '/i')
  assert.equal(env.EU4_EVIDENCE_ROOT, '/evidence')
  assert.equal(env.EXTRA, '1')
  assert.equal(env.SECRET, undefined)
  assert.equal(env.UNRELATED, undefined)
})

test('definitions are buildable with a no-op runner', () => {
  const tools = definitions(async () => ({ ok: true }))
  assert.equal(tools.length, 8)
  assert.equal(tools.filter((tool) => tool.name === 'eu4_research').length, 1)
})

test('the interpreter is resolved to an absolute path and fails closed', () => {
  assert.throws(() => resolvePython(''), /EU4_DSH_PYTHON is not configured/)
  assert.throws(() => resolvePython('/no/such/python'), /not executable/)
  const absolute = resolvePython(process.execPath)
  assert.equal(absolute, process.execPath)
  const bare = resolvePython('node')
  assert.ok(path.isAbsolute(bare), bare)
  assert.ok(fs.existsSync(bare), bare)
})

test('an unusable interpreter becomes a structured tool error', async () => {
  const previous = process.env.EU4_DSH_PYTHON
  delete process.env.EU4_DSH_PYTHON
  try {
    const ctx = fakeContext()
    apply(ctx, {})
    const value = await ctx.registered[0].execute({ op: 'provenance' })
    assert.equal(value.ok, false)
    assert.equal(value.status, 'error')
    assert.match(value.reason, /EU4_DSH_PYTHON/)
  } finally {
    if (previous === undefined) delete process.env.EU4_DSH_PYTHON
    else process.env.EU4_DSH_PYTHON = previous
  }
})

test('the configured interpreter is consumed at mount and fails closed', async () => {
  const ctx = fakeContext()
  apply(ctx, { python: '/no/such/python' })
  const value = await ctx.registered[0].execute({ op: 'provenance' })
  assert.equal(value.ok, false)
  assert.equal(value.status, 'error')
  assert.match(value.reason, /not executable/)
})

test('a missing interpreter rejects the bridge call', async () => {
  await assert.rejects(
    runTool('eu4_session', { op: 'list' }, { python: '/no/such/python', cwd: process.cwd() }),
    /not executable/,
  )
})

test('qualification renders its structured decision without adding whitespace', () => {
  const replay = definitions(() => {}).find((tool) => tool.name === 'eu4_replay')
  const args = { op: 'qualify' }
  const decision = { result: { schema: 'eu4-revision-qualification/v1', required_cases: ['m7-metal'] } }
  assert.equal(replay.output.render(args, decision)[0].text, JSON.stringify(decision))
})

test('qualification launches the trusted Python core for the session workspace', async () => {
  const workspace = fs.mkdtempSync(path.join(os.tmpdir(), 'eu4-qualification-candidate-'))
  try {
    const module = path.join(workspace, 'automation')
    fs.mkdirSync(module)
    fs.writeFileSync(path.join(module, '__init__.py'), '')
    fs.writeFileSync(path.join(module, 'agent_tools.py'),
      "print(" + JSON.stringify(JSON.stringify({ ok: true, qualified: true })) + ")")
    const infra = fileURLToPath(new URL('../../../', import.meta.url))
    const unbounded = fakeContext()
    apply(unbounded, { infra, python: resolvePython('python3') })
    const replayUnbounded = unbounded.registered.find((tool) => tool.name === 'eu4_replay')
    const request = { op: 'qualify', commit: '0'.repeat(40) }
    const exec = { agent: { session: { header: { cwd: workspace } } } }
    assert.match((await replayUnbounded.execute(request, exec)).reason, /bounded native workspace/)
    const ctx = fakeContext()
    apply(ctx, { infra, nativeWorkspace: workspace, python: resolvePython('python3'),
      env: { PYTHONPATH: workspace, EU4_QUALIFICATION_POLICY: '' } })
    const replay = ctx.registered.find((tool) => tool.name === 'eu4_replay')
    const value = await replay.execute(request, exec)
    assert.equal(value.status, 'refused')
    assert.equal(value.outcome.qualified, false)
    assert.match(value.reason, /qualification policy is unconfigured/)
  } finally {
    fs.rmSync(workspace, { recursive: true, force: true })
  }
})

test('qualification cancellation waits for the Python owner to finish cleanup', { timeout: 10000 }, async () => {
  const infra = fs.mkdtempSync(path.join(os.tmpdir(), 'eu4-qualification-stop-'))
  const workspace = path.join(infra, 'candidate')
  const controller = new AbortController()
  try {
    fs.mkdirSync(workspace)
    const module = path.join(infra, 'automation')
    fs.mkdirSync(module)
    fs.writeFileSync(path.join(module, '__init__.py'), '')
    fs.writeFileSync(path.join(module, 'agent_tools.py'), `
from pathlib import Path
import signal
import time

def stop(*_):
    time.sleep(0.1)
    Path("stopped").touch()
    raise SystemExit(1)

signal.signal(signal.SIGTERM, stop)
Path("ready").touch()
time.sleep(5)
`)
    const ctx = fakeContext()
    apply(ctx, { infra, nativeWorkspace: workspace, python: resolvePython('python3') })
    const replay = ctx.registered.find((tool) => tool.name === 'eu4_replay')
    const result = replay.execute({ op: 'qualify', commit: '0'.repeat(40) },
      { agent: { session: { header: { cwd: workspace } } }, signal: controller.signal })
    for (let i = 0; i < 250 && !fs.existsSync(path.join(infra, 'ready')); i++) {
      await delay(10)
    }
    assert.ok(fs.existsSync(path.join(infra, 'ready')))
    controller.abort(new Error('operator cancelled'))
    assert.match((await result).reason, /operator cancelled/)
    assert.ok(fs.existsSync(path.join(infra, 'stopped')))
  } finally {
    controller.abort()
    fs.rmSync(infra, { recursive: true, force: true })
  }
})
