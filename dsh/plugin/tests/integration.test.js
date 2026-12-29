/** Native tool routing, result admission, checkpoint sequencing and closure. */
import assert from 'node:assert/strict'
import { execFileSync } from 'node:child_process'
import { createHash } from 'node:crypto'
import fs from 'node:fs'
import os from 'node:os'
import path from 'node:path'
import test from 'node:test'
import { pathToFileURL } from 'node:url'

import { apply } from '../index.js'
import { scientificProgress } from '../progress.js'
import { ToolError, checkpoint } from '../session.js'
import { mountTools } from '../tools.js'

const INFRA = path.resolve(path.dirname(new URL(import.meta.url).pathname), '../../..')
const PYTHON = process.env.EU4_DSH_PYTHON ?? '/usr/bin/python3'
const VALIDATOR = '/validator'
const COMMIT = 'a'.repeat(40), SETTLED = 'b'.repeat(40)
const tick = () => new Promise(resolve => setImmediate(resolve))
const stream = text => ({ readFrom: () => ({ text: text ?? '', lossy: false }) })
const deferred = () => {
  let resolve
  const promise = new Promise(done => { resolve = done })
  return { promise, resolve }
}
const binding = path => ({ path, root: '/candidate/.build', workspace: '/candidate' })
const captureFixture = (files = { exe: ['/original', 'exe-sha'] }, candidate) => ({
  deadline: 100, limit: 120, workspace: '/candidate',
  files, ...(candidate ? { candidate } : {}) })

function write(root, relative, value) {
  const target = path.join(root, relative)
  fs.mkdirSync(path.dirname(target), { recursive: true })
  fs.writeFileSync(target, value)
}

function scratch(t) {
  const root = fs.mkdtempSync(path.join(os.tmpdir(), 'eu4-native-'))
  t.after(() => fs.rmSync(root, { recursive: true, force: true }))
  return root
}

function setEnv(t, key, value) {
  const previous = process.env[key]
  process.env[key] = value
  t.after(() => previous === undefined ? delete process.env[key] : process.env[key] = previous)
}

function toolHarness(t, options = {}) {
  const root = scratch(t), evidence = path.join(root, 'evidence')
  const workspace = path.join(root, 'candidate')
  fs.mkdirSync(workspace)
  fs.mkdirSync(path.join(evidence, 'research'), { recursive: true })
  fs.writeFileSync(path.join(evidence, 'research', 'diagnostic.bgra'), 'diagnostic')
  fs.mkdirSync(path.join(evidence, 'research', 'workload'))
  const mounted = new Map(), spawned = [], confined = [], operational = []
  const services = {
    sandboxPolicy: { resolve: () => ({ mode: 'workspace-write', workspaceRoot: workspace }) },
    sandbox: { confine: async argv => {
      options.onConfine?.()
      if (options.confineGate) await options.confineGate
      confined.push(argv)
      return { argv }
    } },
    subprocess: { spawn(spec) {
      if (options.spawnFailure) throw options.spawnFailure
      spawned.push(spec)
      const option = value => typeof value === 'function' ? value(spec) : value
      return { done: Promise.resolve({ exitCode: option(options.exitCode) ?? 0,
          signal: options.signal ?? null }),
        collected: { stdout: { readFrom: () => ({ text: option(options.stdout) ??
            JSON.stringify(defaultStdout(spec)), lossy: !!options.lossy }) },
          stderr: { readFrom: () => ({ text: option(options.stderr) ?? '', lossy: false }) } },
        waitForExit: () => Promise.resolve(true) }
    } },
  }
  const defaultStdout = spec => {
    const module = spec.argv[spec.argv.indexOf('-m') + 1], emulate = module === 'tools.emulate'
    return { operation: emulate ? 'emulate' : 'resolve',
      status: emulate ? 'completed' : module === 'tools.compare' ? 'exact' : 'present',
      verdict: module === 'tools.function_differential' ? 'agree' : 'pass',
      execution: 'completed', ok: true, exact: true, format_version: 1, programs: [],
      format: 'eu4-function-differential/v2', function: 'gfx_set_constant_buffer',
      disposition: 'exact', cases: [], candidate_commit: COMMIT, validator_commit: COMMIT,
      diagnostic: true, source: {}, evidence_root: '/evidence',
      operational: { ok: true, settled: true, problems: [] } }
  }
  const ctx = { logger: { info() {} }, effect: fn => fn(), get: name => services[name],
    tools: { register: definition => { mounted.set(definition.name, definition); return () => {} },
      executable: name => mounted.get(name),
      guard: () => () => {} } }
  const session = { owns: () => true, open: () => true,
    signal: () => options.sessionSignal ?? new AbortController().signal,
    failOperational: (agent, details) => { operational.push(details); return true },
    qualificationTarget: options.qualificationTarget ?? (async () => SETTLED),
    ...(options.modifiedPaths ? { modifiedPaths: async () => new Set(options.modifiedPaths) } : {}),
    trackLive: options.trackLive ?? (() => {}) }
  mountTools(ctx, { python: PYTHON,
    roots: { candidate: workspace, integration: INFRA, validator: VALIDATOR },
    validatorCommit: COMMIT, integrationCommit: options.integrationCommit, evidenceRoot: evidence,
    ...(options.researchCorpus ? { researchCorpus: options.researchCorpus } : {}),
    ...(options.emulateAvailable !== undefined ? { emulateAvailable: options.emulateAvailable } : {}),
    qualifierEnvironment: { PATH: '/usr/bin:/bin', HOME: root, TMPDIR: root }, session,
    live: options.live ?? null })
  return { root, workspace, evidence, spawned, confined, mounted, operational,
    execute: (name, args) => mounted.get(name).execute(args,
      { agent: {}, signal: new AbortController().signal }) }
}

const COMPARE = { reference: 'evidence/ref.bgra', actual: '.build/result.bgra', width: 16,
  height: 1, reference_layout: 'BGRA8', reference_origin: 'lower_left',
  actual_layout: 'BGRA8', actual_origin: 'top_left' }

test('eu4_trace constructs each execution configuration explicitly', async t => {
  const offline = toolHarness(t)
  assert.equal(offline.mounted.has('eu4_trace'), false)
  assert.equal(offline.mounted.has('eu4_capture'), false)
  const capture = captureFixture({ exe: ['/original', 'exe-sha'],
    library: ['/approved', 'lib-sha'], placement: ['/placement.dylib', 'p'],
    isolate: ['/isolate.dylib', 'i'], window_probe: ['/probe', 'w'] },
  binding('/candidate/.build/metal.dylib'))
  const live = { capture,
    candidateGl: binding('/candidate/.build/x86_64/libeu4-gl-live.dylib') }
  const routing = toolHarness(t, { live })
  const traceBase = { ...capture }
  delete traceBase.candidate
  const baseInput = { function: '_GfxCreateDepthStencilState', rva: '0x15e9d61' }
  const input = (mode, fields = {}) => ({ ...baseInput, mode, ...fields })
  await assert.rejects(routing.execute('eu4_trace', input('gl-live')), /replacement is required/)
  for (const [fields, problem] of [
    [{ memory: [''] }, /array of strings/], [{ memory: 'not-json' }, /array of strings/],
    [{ invocation: '1' }, /invocation.*JSON integer.*1000000.*default 1/],
    [{ invocation: 1000001 }, /invocation.*1000000/],
    [{ count: 0 }, /count.*1 to 64.*default 1/], [{ count: 65 }, /count.*1 to 64/],
    [{ caller_rva: 'bad' }, /caller_rva/], [{ caller_rva: 123 }, /caller_rva/],
  ]) await assert.rejects(routing.execute('eu4_trace', input('gl', fields)), problem)
  assert.equal(routing.spawned.length, 0)
  const association = path.join(routing.evidence, 'research', 'association')
  fs.mkdirSync(association, { recursive: true })
  const base = ['--function', baseInput.function, '--rva', baseInput.rva]
  const memory = ['description=rsi:0:40', 'object@exit=rax:0:76']
  const observe = (registers, selectors) => [
    ...registers.flatMap(register => ['--observe-register', register]),
    ...selectors.flatMap(selector => ['--observe-memory', selector])]
  const cases = [
    { input: input('gl', { memory: JSON.stringify(['description=rsi:0:40']),
        registers: JSON.stringify(['rdi', 'rsi', 'rax']) }),
      operator: { ...traceBase, candidate: undefined },
      args: [...base, '--mode', 'gl',
        ...observe(['rdi', 'rsi', 'rax'], ['description=rsi:0:40'])] },
    { input: input('gl-live', { replacement: 'eu4_gl_live_create_depth_stencil_state',
        registers: ['rsi', 'rax'], memory, invocation: 1, count: 1, caller_rva: '0x146e986' }),
      operator: { ...traceBase, candidate: live.candidateGl, candidateRole: 'gl' },
      args: [...base, '--mode', 'gl-live', '--replacement-symbol',
        'eu4_gl_live_create_depth_stencil_state', ...observe(['rsi', 'rax'], memory),
        '--caller-rva', '0x146e986', '--invocation', '1', '--count', '1'] },
    { input: input('metal-live', { replacement: 'eu4_metal_live_create_depth_stencil_state',
        registers: ['rsi', 'rax'], memory, prepared_association: 'evidence:association' }),
      operator: { ...traceBase, candidate: capture.candidate, candidateRole: 'metal' },
      args: [...base, '--mode', 'metal-live', '--replacement-symbol',
        'eu4_metal_live_create_depth_stencil_state', ...observe(['rsi', 'rax'], memory),
        '--prepared-association', 'evidence:association'] },
  ]
  for (const { input, operator, args } of cases) {
    await routing.execute('eu4_trace', input)
    const spawn = routing.spawned.at(-1)
    assert.equal(spawn.cwd, INFRA)
    assert.deepEqual(spawn.argv.slice(0, 6),
      [PYTHON, '-E', '-s', '-B', '-m', 'tools.trace'])
    assert.deepEqual(spawn.argv.slice(6), ['--operator', JSON.stringify(operator), ...args])
  }
  assert.equal(routing.confined.length, 0)
  await assert.rejects(toolHarness(t, { live: { capture: captureFixture() } }).execute('eu4_trace', {
    function: 'f', rva: '0x15e9d61', mode: 'metal-live',
    replacement: 'eu4_metal_live_create_depth_stencil_state' }),
  /no operator-authorized Metal candidate/)
})

test('the composed O, G, guard and comparison dispatch uses returned acquisition references', async t => {
  const capture = captureFixture(undefined,
    binding('/candidate/.build/x86_64/libeu4-metal-live.dylib'))
  const live = { capture,
    candidateGl: binding('/candidate/.build/x86_64/libeu4-gl-live.dylib') }
  const routing = toolHarness(t, { live,
    stdout: spec => {
      if (!spec.argv.includes('tools.trace')) return JSON.stringify({
        disposition: 'divergent', findings: ['vertex buffer slot 0 differs'],
        diagnostic: true })
      const option = flag => spec.argv[spec.argv.indexOf(flag) + 1]
      if (option('--mode') === 'metal-live') return JSON.stringify({
        ok: true, status: 'observed',
        acquisition: path.join(routing.evidence, 'research', 'dsh-trace-metal-guard'),
        operational: { ok: true, settled: true, problems: [], execution_outcome: 'completed' },
        scientific: { status: 'observed', metal: { boundary: '_GfxNewBoundary' } },
      })
      const candidate = option('--mode') === 'gl-live'
      return JSON.stringify({
        ok: true, acquisition: path.join(routing.evidence, 'research', candidate
          ? 'dsh-trace-candidate' : 'dsh-trace-reference'),
        operational: { ok: true, settled: true, problems: [] },
      })
    },
    exitCode: spec => spec.argv.includes('validation.function_compare') ? 1 : 0 })
  for (const name of ['dsh-trace-reference', 'dsh-trace-candidate', 'dsh-trace-metal-guard'])
    write(routing.evidence, `research/${name}/native/request.json`, '{}')
  const trace = { function: '_GfxSetVertexBuffers', rva: '0x15ebf41',
    memory: ['handle=rdi:0:8', 'master=rdi:0x64:0x10d:indirect',
      'buffer_element=rdx:0:8', 'buffer_header=rdx:0:12:indirect'],
    invocation: 2, count: 3 }
  const reference = await routing.execute('eu4_trace', { ...trace, mode: 'gl' })
  const candidate = await routing.execute('eu4_trace', { ...trace, mode: 'gl-live',
    replacement: 'eu4_gl_live_set_vertex_buffers', site: 'vertex_buffers' })
  for (const argv of routing.spawned.slice(0, 2).map(spawn => spawn.argv))
    assert.deepEqual(['--function', '--rva', '--invocation', '--count'].map(flag =>
      argv[argv.indexOf(flag) + 1]),
      ['_GfxSetVertexBuffers', '0x15ebf41', '2', '3'])
  assert.equal(routing.spawned[1].argv[
    routing.spawned[1].argv.indexOf('--site') + 1], 'vertex_buffers')
  assert.notEqual(reference.acquisition, candidate.acquisition)
  await assert.rejects(routing.execute('eu4_trace', { ...trace, mode: 'gl-live',
    replacement: 'eu4_gl_live_set_vertex_buffers', site: 'bad site' }),
  /bounded installation selector/)
  const research = path.join(routing.evidence, 'research')
  const retain = acquisition => `evidence:${path.relative(research, acquisition)}`
  const result = await routing.execute('eu4_live_compare', {
    reference: retain(reference.acquisition), candidate: retain(candidate.acquisition),
    out: '.build/live' })
  assert.deepEqual(result, { disposition: 'divergent',
    findings: ['vertex buffer slot 0 differs'], diagnostic: true })
  const spawn = routing.spawned.at(-1)
  assert.deepEqual(spawn.argv.slice(6), [
    '--reference', path.join(research, 'dsh-trace-reference'),
    '--candidate', path.join(research, 'dsh-trace-candidate'),
    '--out', path.join(routing.workspace, '.build/live')])
  const guard = await routing.execute('eu4_trace', {
    function: '_GfxCreateDepthStencilState', rva: '0x15e9d61', mode: 'metal-live',
    replacement: 'eu4_metal_live_create_depth_stencil_state',
    memory: ['description=rsi:0:40', 'object@exit=rax:0:76'] })
  assert.equal(guard.ok, true)
  assert.equal(guard.status, 'observed')
  assert.equal(guard.scientific.status, 'observed')
  assert.equal(guard.operational.execution_outcome, 'completed')
  assert.equal(guard.scientific.metal.boundary, '_GfxNewBoundary')
  assert.equal(guard.acquisition,
    path.join(research, 'dsh-trace-metal-guard'))
  assert.ok(fs.existsSync(guard.acquisition))
})

test('eu4_live_compare and eu4_capture enforce their input boundaries', async t => {
  const routing = toolHarness(t)
  for (const name of ['dsh-trace-a', 'dsh-trace-b']) {
    write(routing.evidence, `research/${name}/native/request.json`, '{}')
  }
  await routing.execute('eu4_live_compare', { reference: 'evidence:dsh-trace-a',
    candidate: 'evidence:dsh-trace-b', out: '.build/live',
    reference_invocation: 3, candidate_invocation: 1 })
  const spawn = routing.spawned.at(-1)
  assert.equal(spawn.cwd, routing.workspace)
  const evidence = routing.evidence
  assert.deepEqual(spawn.argv.slice(6), ['--reference', path.join(evidence, 'research/dsh-trace-a'),
    '--candidate', path.join(evidence, 'research/dsh-trace-b'),
    '--out', path.join(routing.workspace, '.build/live'),
    '--reference-invocation', '3', '--candidate-invocation', '1'])
  for (const bad of [{ reference_invocation: 0 }, { candidate_invocation: '1' }, { reference_invocation: 1000001 }]) {
    await assert.rejects(routing.execute('eu4_live_compare',
      { reference: 'evidence:dsh-trace-a', candidate: 'evidence:dsh-trace-b', out: '.build/live', ...bad }),
    /JSON integer/)
  }
  await assert.rejects(routing.execute('eu4_live_compare',
    { reference: 'evidence:../outside', candidate: 'evidence:a', out: 'out' }),
  /admitted diagnostic reference/)
  await assert.rejects(routing.execute('eu4_live_compare',
    { reference: '.build/forged', candidate: 'evidence:a', out: 'out' }),
  /retained acquisition/)
  const capture = { modes: ['gl', 'metal-live'], limit: 50, deadline: 120,
    candidate: { path: '/candidate/.build/x86_64/libeu4-metal-live.dylib', root: '/candidate/.build' },
    files: { library: ['/approved', 'digest'] } }
  const candidateGl = { path: '/candidate/.build/x86_64/libeu4-gl-live.dylib',
    root: '/candidate/.build', workspace: '/candidate' }
  const missing = toolHarness(t)
  assert.equal(missing.mounted.has('eu4_capture'), false)
  assert.equal(missing.mounted.has('eu4_trace'), false)
  assert.equal(missing.operational.length, 0)
  const captureRouting = toolHarness(t, { live: { capture, candidateGl } })
  for (const [args, pattern] of [
    [{ request: '/outside' }, /candidate-relative/],
    [{ mode: 'metal-live', request: 'prepared' }, /cannot be combined/],
    [{ mode: 'gl', request: 'prepared' }, /cannot be combined/],
    [{ mode: 'gl', prepared_association: 'evidence:e3b' }, /requires mode metal-live/],
    [{ mode: 'gl', selection: ['frames'] }, /JSON object/],
    [{ prepared_association: 'evidence:e3b' }, /requires mode metal-live/],
    [{ selection: { frames: 1 } }, /requires mode gl/],
  ]) await assert.rejects(captureRouting.execute('eu4_capture', args), pattern)
  await captureRouting.execute('eu4_capture', { request: 'prepared', operator: { mode: 'gl', limit: 999 },
    candidate: { path: '/evil' }, modes: ['gl'] })
  assert.deepEqual(captureRouting.spawned[0].argv, [PYTHON, '-E', '-s', '-B', '-m', 'tools.capture',
    'acquire', path.join(captureRouting.workspace, 'prepared'),
    JSON.stringify({ ...capture, candidateGl })])
  await captureRouting.execute('eu4_capture', { mode: 'metal-live',
    selection: { present_indices: [1, 613] }, prepared_association: 'evidence:e3b-consolidated-association' })
  assert.deepEqual(captureRouting.spawned[1].argv, [PYTHON, '-E', '-s', '-B', '-m', 'tools.capture',
    'acquire-metal', JSON.stringify({ ...capture, candidateGl }),
    '--selection', JSON.stringify({ present_indices: [1, 613] }), '--prepared-association', 'evidence:e3b-consolidated-association'])
  await captureRouting.execute('eu4_capture', { mode: 'gl',
    selection: { frames: 1, skip_presentations: 300 } })
  assert.deepEqual(captureRouting.spawned[2].argv, [PYTHON, '-E', '-s', '-B', '-m', 'tools.capture',
    'acquire-gl', JSON.stringify({ ...capture, candidateGl }),
    '--selection', JSON.stringify({ frames: 1, skip_presentations: 300 })])
})

test('retained framebuffer comparisons use the bound integration worker', async t => {
  const h = toolHarness(t, { integrationCommit: COMMIT, stdout: JSON.stringify({
    exact: false, pixels: 1, mismatched_pixels: 1, comparator_revision: COMMIT,
  }) })
  const inputs = ['dsh-capture-original/acquisition/frame-0-pre.bgra',
    'dsh-metal-candidate/metal-live/checkpoint-present-later.bgra',
    'dsh-capture-stability/acquisition/frame-0-pre.bgra', 'dsh-capture-held-out/acquisition/frame-0-pre.bgra']
  for (const input of inputs) {
    const file = path.join(h.evidence, 'research', input)
    fs.mkdirSync(path.dirname(file), { recursive: true })
    fs.writeFileSync(file, 'image')
  }
  const [reference, actual, extra, held_out] = inputs.map(value => 'evidence:' + value)
  assert.equal((await h.execute('eu4_compare', { reference, actual, stability_references: [extra],
    held_out, minimum_stable_percent: 15 })).mismatched_pixels, 1)
  assert.deepEqual(h.spawned[0].argv.slice(-6), [
    '--stability-reference', path.join(h.evidence, 'research', inputs[2]),
    '--held-out', path.join(h.evidence, 'research', inputs[3]), '--minimum-stable-percent', '15'])
  await assert.rejects(h.execute('eu4_compare', { reference, actual, stability_references: ['local.bgra'] }),
    /requires a retained original frame/)

  assert.equal(h.spawned[0].cwd, INFRA)
  assert.ok(h.spawned[0].argv.includes('--reviewed-frames'))
  assert.equal(h.confined.length, 0)
  await assert.rejects(h.execute('eu4_compare', { reference: 'in', actual }), /retained reference/)
})

test('infrastructure failures block independently of scientific and request results', async t => {
  const summary = (cases, report = '/qualification/q.json') => ({
    candidate_commit: COMMIT, validator_commit: COMMIT, independent: true, focused: false,
    verdict: cases.every(entry => entry.status === 'exact') ? 'pass' : 'fail', cases, report,
  })
  for (const status of ['missing_toolchain', 'missing_evidence', 'inapplicable_environment',
    'invalid_provenance']) {
    const prerequisite = toolHarness(t, { exitCode: 1, stdout: JSON.stringify(summary([
      { id: 'synthetic-gl', status, problems: ['prerequisite detail'] }])) })
    await assert.rejects(prerequisite.execute('eu4_qualify', {}),
      new RegExp(`qualification prerequisite failed: report=/qualification/q.json; case=synthetic-gl; status=${status}; reason=prerequisite detail`))
    assert.equal(prerequisite.operational.length, 1)
  }
  const scientific = toolHarness(t, { exitCode: 1, stdout: JSON.stringify(summary([
    { id: 'synthetic-gl', status: 'different', problems: ['pixel differs'] },
    { id: 'sprite', status: 'unsupported', problems: ['unimplemented'] }])) })
  const value = await scientific.execute('eu4_qualify', {})
  assert.equal(value.verdict, 'fail')
  assert.equal(scientific.operational.length, 0)
  const candProv = toolHarness(t, { exitCode: 1, stdout: JSON.stringify(summary([
    { id: 'candidate', status: 'invalid_provenance',
      problems: ['candidate redefines the trusted interface renderer/engine/gfx_draw.hpp'] }])) })
  const candValue = await candProv.execute('eu4_qualify', {})
  assert.equal(candValue.verdict, 'fail')
  assert.equal(candProv.operational.length, 0)
  const candToolchain = toolHarness(t, { exitCode: 1, stdout: JSON.stringify(summary([
    { id: 'candidate', status: 'missing_toolchain', problems: ['clang missing'] }])) })
  await assert.rejects(candToolchain.execute('eu4_qualify', {}), /missing_toolchain/)
  assert.equal(candToolchain.operational.length, 1)

  for (const [options, args, error, blocked] of [
    [{ qualificationTarget: () => { throw new ToolError('qualification requires a clean candidate worktree') } },
      {}, /clean candidate worktree/, 0],
    [{ qualificationTarget: () => { throw new Error('git operation failed') } },
      {}, /argument construction failed: git operation failed/, 1],
    [{ exitCode: 2, stdout: 'qualification refused: execution_error: unknown case absent\n' },
      { case: 'absent' }, /unknown case/, 0],
    [{ exitCode: 2, stdout: 'qualification refused: invalid_provenance: validator worktree is dirty\n' },
      {}, /failed before producing/, 1],
  ]) {
    const harness = toolHarness(t, options)
    await assert.rejects(harness.execute('eu4_qualify', args), error)
    assert.equal(harness.operational.length, blocked)
  }
  const unavailable = toolHarness(t)
  fs.rmSync(unavailable.evidence, { recursive: true, force: true })
  fs.writeFileSync(unavailable.evidence, 'blocked')
  await assert.rejects(unavailable.execute('eu4_qualify', {}), /output root is unavailable/)
  assert.equal(unavailable.operational.length, 1)
})

test('non-live tools reject malformed results and separate request, operational and scientific outcomes', async t => {
  const calls = {
    research: ['eu4_research', { operation: 'resolve', target: 'x' }],
    emulate: ['eu4_emulate', { request: 'req', out: '.build/out' }],
    replay: ['eu4_replay', { backend: 'gl', input: '.build/in', out: '.build/out' }],
    compare: ['eu4_compare', COMPARE],
    translate: ['eu4_translate', { input: '.build/in', out: '.build/out' }],
    function: ['eu4_function_compare', { function: 'f', experiment: 'in', out: 'out' }],
    live: ['eu4_live_compare', { reference: 'evidence:workload', candidate: 'evidence:workload', out: 'out' }],
    inspect: ['eu4_inspect', {}],
    qualify: ['eu4_qualify', {}],
  }
  for (const [tool, args] of Object.values(calls))
    for (const stdout of ['{}', '{"unexpected_field":true}', '{"operational":{"ok":"false"}}']) {
      const harness = toolHarness(t, { stdout })
      await assert.rejects(harness.execute(tool, args), /operational failure/)
      assert.equal(harness.operational.length, 1, `${tool} ${stdout}`)
    }
  for (const [[tool, args], value, error, blocked] of [
    [calls.research, { operation: 'resolve', status: 'invalid', detail: 'bad query' }, /bad query/, 0],
    [calls.emulate, { operation: 'emulate', status: 'timeout', detail: 'late' }, /operational failure/, 1],
    [calls.function, { status: 'unavailable',
      detail: 'required function-identity prerequisite: corpus unavailable' },
      /operational failure/, 1],
    [calls.emulate, { operation: 'emulate', status: 'unsupported', result: {} }, undefined, 0],
    [calls.compare, { status: 'incomplete', exact: false }, undefined, 0],
    [calls.research, { operation: 'resolve', status: 'unknown' }, /unrecognized result/, 1],
    [calls.replay, { execution: 'unknown', ok: true }, /unrecognized result/, 1],
    [calls.translate, { format_version: 2, programs: [] }, /unrecognized result/, 1],
    [calls.function, { format: 'eu4-function-differential/v2', verdict: 'unknown', function: 'f' },
      /unrecognized result/, 1],
    [calls.live, { disposition: 'unknown' }, /unrecognized result/, 1],
    [calls.qualify, { verdict: 'unknown', cases: [], candidate_commit: 'a', validator_commit: 'b' },
      /unrecognized result/, 1],
  ]) {
    const harness = toolHarness(t, { stdout: JSON.stringify(value) })
    if (error) await assert.rejects(harness.execute(tool, args), error)
    else assert.deepEqual(await harness.execute(tool, args), value)
    assert.equal(harness.operational.length, blocked)
  }
})

test('scientific tools route to their execution roots with confinement', async t => {
  setEnv(t, 'G1_SENTINEL', 'leak')
  setEnv(t, 'JAVA_HOME', '/java')
  setEnv(t, 'GHIDRA_INSTALL', '/ghidra')
  const routing = toolHarness(t)
  const p = value => path.join(routing.workspace, value)
  const lastArgv = () => routing.spawned.at(-1).argv.slice(6)
  setEnv(t, 'EU4_RESEARCH_CORPUS', '/retained/static-corpus')
  for (const [toolName, { parameters: s }] of routing.mounted) {
    assert.deepEqual([s.type, s.additionalProperties, typeof s.properties], ['object', false, 'object'], toolName)
    assert.ok(Object.values(s.properties).every(spec => !('required' in spec)), toolName)
  }
  const definition = routing.mounted.get('eu4_research')
  assert.deepEqual(definition.parameters.properties.operation.enum,
    ['resolve', 'search_text', 'function', 'decompile', 'callers', 'callees'])
  assert.deepEqual(definition.parameters.required, ['operation', 'target'])
  const liveRouting = toolHarness(t, { live: { capture: captureFixture() } })
  assert.deepEqual(liveRouting.mounted.get('eu4_trace').parameters.required, ['function', 'rva', 'mode'])
  assert.equal(routing.mounted.has('eu4_trace'), false)
  assert.equal(routing.mounted.has('eu4_capture'), false)
  assert.match(definition.description, /symbol or 0x RVA/)
  assert.match(definition.description, /Ghidra pseudocode/)
  fs.writeFileSync(p('in'), '{}')
  fs.mkdirSync(path.join(routing.evidence, 'research', 'trace-acquisition'), { recursive: true })
  fs.symlinkSync(routing.evidence, p('external'))
  fs.symlinkSync(p('missing'), p('dangling'))
  for (const [name, args, module, cwd, expected] of [
    ['eu4_research', { operation: 'function', target: '0x15ec36a' }, 'tools.research',
      routing.workspace, ['function', '0x15ec36a']],
    ['eu4_research', { operation: 'callers', target: '_GfxSetConstantBuffer', offset: 30,
      limit: 30 }, 'tools.research', routing.workspace,
      ['callers', '_GfxSetConstantBuffer', '--offset', '30', '--limit', '30']],
    ['eu4_research', { operation: 'search_text', target: 'glBindTexture', offset: 1,
      limit: 2, out: 'out/r' }, 'tools.research', routing.workspace,
      ['search_text', 'glBindTexture', '--offset', '1', '--limit', '2', '--out', p('out/r')]],
    ['eu4_replay', { backend: 'metal', input: 'in', out: '.build/out', program: '.build/prog',
      observations: ['5:0', '6:3', '281:5'], timeout: 4 },
      'tools.replay', routing.workspace, ['--backend', 'metal', '--input', p('in'), '--out', p('.build/out'),
        '--program', p('.build/prog'), '--observe', '5:0', '--observe', '6:3', '--observe', '281:5',
        '--timeout', '4']],
    ['eu4_compare', COMPARE, 'tools.compare', routing.workspace, ['--reference', p(COMPARE.reference),
      '--actual', p(COMPARE.actual), '--width', '16', '--height', '1', '--reference-layout', 'BGRA8',
      '--reference-origin', 'lower_left', '--actual-layout', 'BGRA8', '--actual-origin', 'top_left']],
    ['eu4_translate', { input: 'in', out: '.build/translated' }, 'tools.shader_translate',
      routing.workspace, ['--input', p('in'), '--out', p('.build/translated')]],
    ['eu4_emulate', { request: 'in', timeout: 5 }, 'tools.emulate', routing.workspace,
      ['--request', p('in'), '--timeout', '5']],
    ['eu4_function_compare', { function: 'gfx_set_constant_buffer', experiment: 'in',
      observation: 'evidence:trace-acquisition', host: '.build/host', out: '.build/diff' },
      'tools.function_differential', routing.workspace,
      ['--function', 'gfx_set_constant_buffer', '--experiment', p('in'),
        '--out', p('.build/diff'),
        '--observation', path.join(routing.evidence, 'research', 'trace-acquisition'),
        '--host', p('.build/host')]],
  ]) {
    await routing.execute(name, args)
    const spawn = routing.spawned.at(-1)
    assert.deepEqual(spawn.argv.slice(0, 6), [PYTHON, '-E', '-s', '-B', '-m', module])
    assert.deepEqual(spawn.argv.slice(6), expected)
    assert.equal(spawn.cwd, cwd)
    assert.equal(spawn.env.G1_SENTINEL, undefined)
    if (name === 'eu4_research') assert.equal(spawn.env.EU4_RESEARCH_CORPUS, '/retained/static-corpus')
    if (name === 'eu4_emulate') {
      assert.equal(spawn.env.JAVA_HOME, '/java')
      assert.equal(spawn.env.GHIDRA_INSTALL, '/ghidra')
    }
    assert.equal(routing.confined.length, routing.spawned.length)
  }
  for (const [input, module, expected] of [
    [{}, 'tools.evidence', []],
    [{ limit: 5, offset: 5 }, 'tools.evidence', ['--limit', '5', '--offset', '5']],
    [{ input: 'in', limit: 2, offset: 3 }, 'tools.evidence',
      ['--input', p('in'), '--limit', '2', '--offset', '3']],
    [{ input: 'in', operation: 5 }, 'tools.evidence',
      ['--input', p('in'), '--operation', '5']],
    [{ input: 'evidence:workload', resource: 'r' }, 'tools.evidence',
      ['--input', path.join(routing.evidence, 'research', 'workload'), '--resource', 'r']]]) {
    await routing.execute('eu4_inspect', input)
    const spawn = routing.spawned.at(-1)
    assert.equal(spawn.cwd, routing.workspace)
    assert.deepEqual(spawn.argv.slice(0, 6), [PYTHON, '-E', '-s', '-B', '-m', module])
    assert.deepEqual(spawn.argv.slice(6), expected)
  }
  await assert.rejects(routing.execute('eu4_function_compare', {
    function: 'gfx_set_constant_buffer', experiment: 'in', observation: 'in', out: '.build/diff',
  }), /retained acquisition/)
  await assert.rejects(routing.execute('eu4_function_compare', {
    function: 'gfx_set_constant_buffer', experiment: 'in',
    observation: 'evidence:../outside', out: '.build/diff',
  }), /admitted diagnostic reference/)
  await routing.execute('eu4_emulate', { request: 'req', out: 'evidence-artifact' })
  assert.deepEqual(lastArgv(), ['--request', p('req'), '--out', p('evidence-artifact')])
  assert.equal(routing.spawned.at(-1).env.JAVA_HOME, '/java')
  assert.equal(routing.spawned.at(-1).env.GHIDRA_INSTALL, '/ghidra')
  await routing.execute('eu4_replay', { backend: 'gl', input: 'evidence:workload',
    out: '.build/evidence-replay' })
  assert.deepEqual(lastArgv(), ['--backend', 'gl', '--input',
    path.join(routing.evidence, 'research', 'workload'), '--out', p('.build/evidence-replay')])
  await routing.execute('eu4_translate', { input: 'evidence:workload',
    out: '.build/evidence-translate' })
  assert.deepEqual(lastArgv(), ['--input',
    path.join(routing.evidence, 'research', 'workload'), '--out', p('.build/evidence-translate')])
  fs.writeFileSync(path.join(routing.evidence, 'research', 'workload', 'workload.json'), '{}')
  await assert.rejects(routing.execute('eu4_replay', {
    backend: 'gl', input: 'evidence:workload/workload.json', out: '.build/file-replay',
  }), /directory, not a file/)
  fs.rmSync(path.join(routing.evidence, 'research', 'workload', 'workload.json'))
  // A nested symlink out of the admitted diagnostic tree is refused.
  fs.mkdirSync(path.join(routing.evidence, 'workloads'))
  fs.writeFileSync(path.join(routing.evidence, 'workloads', 'protected.bin'), 'protected')
  fs.symlinkSync(path.join(routing.evidence, 'workloads'),
    path.join(routing.evidence, 'research', 'workload', 'link'))
  await assert.rejects(routing.execute('eu4_replay', {
    backend: 'gl', input: 'evidence:workload', out: '.build/symlinked-replay',
  }), /diagnostic reference/)
  await assert.rejects(routing.execute('eu4_translate', {
    input: 'evidence:workload', out: '.build/symlinked-translate',
  }), /diagnostic reference/)
  await routing.execute('eu4_compare', {
    reference_manifest: 'in', actual_manifest: 'in',
    first_operation: 0, operation_count: 7 })
  assert.deepEqual(lastArgv(), ['--reference-manifest', p('in'), '--actual-manifest', p('in'),
    '--first-operation', '0', '--operation-count', '7'])
  // Mixed modes are forwarded verbatim: the scientific owner decides, not JS.
  await routing.execute('eu4_compare', { ...COMPARE, reference: 'evidence:diagnostic.bgra',
    first_operation: 0 })
  assert.ok(lastArgv().includes('--first-operation'))
  assert.ok(lastArgv().includes(path.join(routing.evidence, 'research', 'diagnostic.bgra')))
  const beforeRefusals = routing.spawned.length
  assert.equal(beforeRefusals, 18)
  for (const [key, value] of [['input', p('in')], ['input', '../evidence'],
    ['input', 'external'], ['out', 'external/absent/output'], ['input', 'dangling']]) {
    await assert.rejects(routing.execute('eu4_replay', {
      backend: 'gl', input: 'in', out: '.build/new', [key]: value,
    }), /candidate-relative path/)
  }
  await assert.rejects(routing.execute('eu4_translate', { input: 'in', out: '../evidence' }),
    /candidate-relative path/)
  await assert.rejects(routing.execute('eu4_compare', {
    ...COMPARE, reference_manifest: '../evidence/q.json' }), /candidate-relative path.*evidence:<path>/)
  await assert.rejects(routing.execute('eu4_compare', {
    ...COMPARE, reference: 'evidence:../workloads/offscreen' }), /diagnostic reference/)
  await assert.rejects(routing.execute('eu4_inspect', { input: 'evidence:absent.bgra' }),
    /diagnostic reference/)
  const blocked = p('blocked'), denied = path.join(routing.evidence, 'research/denied')
  fs.mkdirSync(blocked); fs.writeFileSync(path.join(blocked, 'entry'), '{}')
  fs.mkdirSync(denied)
  fs.chmodSync(blocked, 0); fs.chmodSync(denied, 0)
  try {
    let failures = routing.operational.length
    for (const [tool, args] of [
      ['eu4_translate', { input: 'blocked/entry', out: '.build/blocked' }],
      ['eu4_inspect', { input: 'evidence:denied' }],
    ]) {
      await assert.rejects(routing.execute(tool, args), /argument construction failed/)
      assert.equal(routing.operational.length, ++failures)
    }
  } finally {
    fs.chmodSync(blocked, 0o755); fs.chmodSync(denied, 0o755)
  }
  assert.equal(routing.spawned.length, beforeRefusals)
  setEnv(t, 'JAVA_HOME', '/java')
  const harness = toolHarness(t, { researchCorpus: '/bound/static-corpus' })
  await harness.execute('eu4_qualify', { case: 'synthetic-gl',
    candidate: '/evil', commit: 'deadbeef', validator_commit: 'c'.repeat(40), out: '/tmp/x' })
  const argv = harness.spawned[0].argv
  const value = flag => argv[argv.indexOf(flag) + 1]
  assert.deepEqual(argv.slice(0, 6), [PYTHON, '-E', '-s', '-B', '-m', 'validation.qualify'])
  assert.deepEqual([value('--candidate'), value('--commit'), value('--validator-commit'), value('--case')],
    [harness.workspace, SETTLED, COMMIT, 'synthetic-gl'])
  assert.ok(argv.includes('--json-summary'))
  assert.ok(value('--out').startsWith(`${harness.evidence}/qualification/`))
  assert.equal(harness.spawned[0].cwd, VALIDATOR)
  assert.equal(harness.confined.length, 0)
  assert.equal(harness.spawned[0].env.JAVA_HOME, undefined)
  assert.deepEqual([harness.spawned[0].env.PATH, harness.spawned[0].env.HOME,
    harness.spawned[0].env.TMPDIR], ['/usr/bin:/bin', harness.root, harness.root])
  assert.equal(harness.spawned[0].env.EU4_RESEARCH_CORPUS, '/bound/static-corpus')
  const noEmulate = toolHarness(t, { emulateAvailable: false })
  assert.equal(noEmulate.mounted.has('eu4_emulate'), false)
  assert.equal(noEmulate.mounted.size, 8)
  const noEmulateLive = toolHarness(t, { emulateAvailable: false, live: { capture: captureFixture() } })
  assert.equal(noEmulateLive.mounted.has('eu4_emulate'), false)
  assert.equal(noEmulateLive.mounted.size, 10)
})

test('scientific results survive disagreement but not malformed execution', { timeout: 10_000 }, async t => {
  for (const [options, error] of [
    [{ stdout: '{"status":"divergent","exact":false}', exitCode: 1 }, undefined],
    [{ stdout: '{' }, /malformed JSON/],
    [{ lossy: true }, /response limit/],
    [{ stdout: '{"a":1}', exitCode: 2 }, /refused the request/],
    [{ stdout: '[1]' }, /non-object/],
    [{ signal: 'SIGTERM' }, /interrupted/],
  ]) {
    const harness = toolHarness(t, options)
    if (error) await assert.rejects(harness.execute('eu4_compare', COMPARE), error)
    else assert.deepEqual(await harness.execute('eu4_compare', COMPARE), JSON.parse(options.stdout))
  }
  const gate = deferred(), preparation = deferred()
  const controller = new AbortController()
  const delayed = toolHarness(t, { sessionSignal: controller.signal, confineGate: gate.promise,
    onConfine: preparation.resolve })
  const pending = delayed.execute('eu4_compare', COMPARE)
  await preparation.promise
  controller.abort(); gate.resolve()
  await assert.rejects(pending)
  assert.equal(delayed.spawned.length, 0)
  for (const [options, pattern] of [
    [{ stdout: JSON.stringify({ status: 'unavailable', detail: 'corpus unavailable' }) }, /operational failure/],
    [{ stdout: '', stderr: 'Traceback: boom', exitCode: 1 }, /produced no result/],
    [{ spawnFailure: new Error('spawn ENOENT') }, /spawn ENOENT/],
  ]) {
    const harness = toolHarness(t, options)
    await assert.rejects(harness.execute('eu4_research',
      { operation: 'resolve', target: '_GfxSetPrimitiveType' }), pattern)
    assert.equal(harness.operational.length, 1)
  }
  const refused = toolHarness(t, { stdout: '', stderr: 'capture refused', exitCode: 2 })
  await assert.rejects(refused.execute('eu4_compare', COMPARE), /refused the request/)
  assert.equal(refused.operational.length, 0)

  const liveArgs = { reference: 'evidence:workload', candidate: 'evidence:workload', out: '.build/out' }
  for (const [options, pattern, blocked] of [
    [{ stdout: '', stderr: 'NameError: handle', exitCode: 1, modifiedPaths: ['validation/function_compare.py'] },
      /candidate code error/, 0],
    [{ stdout: '{', stderr: 'debug print', exitCode: 0, modifiedPaths: ['validation/function_compare.py'] },
      /candidate code error/, 0],
    [{ stdout: '', stderr: 'NameError: handle', exitCode: 1, modifiedPaths: [] }, /operational failure/, 1],
    [{ stdout: '', stderr: 'eu4-seatbelt: denied', exitCode: 1, modifiedPaths: ['validation/function_compare.py'] },
      /operational failure/, 1],
    [{ stdout: JSON.stringify({ status: 'unavailable', detail: 'corpus unavailable' }), exitCode: 1,
      modifiedPaths: ['validation/function_compare.py'] }, /operational failure/, 1],
  ]) {
    const harness = toolHarness(t, options)
    await assert.rejects(harness.execute('eu4_live_compare', liveArgs), pattern)
    assert.equal(harness.operational.length, blocked)
  }
  let helperWorkspace
  const helperHarness = toolHarness(t, { stdout: '', exitCode: 1, modifiedPaths: ['tools/helper.py'],
    stderr: () => `Traceback (most recent call last):\n  File "${path.join(helperWorkspace, 'tools/helper.py')}", line 9\nNameError: x` })
  helperWorkspace = helperHarness.workspace
  await assert.rejects(helperHarness.execute('eu4_live_compare', liveArgs), /candidate code error/)
  assert.equal(helperHarness.operational.length, 0)
  const privCrash = toolHarness(t, { stdout: '', stderr: 'Traceback', exitCode: 1,
    modifiedPaths: ['validation/qualify.py'] })
  await assert.rejects(privCrash.execute('eu4_qualify', {}), /operational failure/)
  assert.equal(privCrash.operational.length, 1)
})

function git(cwd, ...args) {
  return execFileSync('/usr/bin/git', ['-C', cwd, ...args],
    { encoding: 'utf8', stdio: ['ignore', 'pipe', 'pipe'] }).trim()
}

function repository(t) {
  const root = scratch(t), repo = path.join(root, 'repo'), workspace = path.join(root, 'candidate')
  fs.mkdirSync(repo)
  git(repo, 'init', '-q')
  write(repo, '.gitignore', '.build/\nnode_modules/\n*.log\n')
  write(repo, 'AGENTS.md', 'active instructions\n')
  write(repo, 'AGENTS.migration.md', 'migration instructions\n')
  write(repo, 'tools/rename.py', 'rename = 1\n')
  git(repo, 'add', '.gitignore', 'AGENTS.md', 'AGENTS.migration.md', 'tools/rename.py')
  git(repo, '-c', 'user.name=T', '-c', 'user.email=t@t', 'commit', '-qm', 'start')
  git(repo, 'worktree', 'add', '-qb', 'candidate', workspace)
  const gitDir = git(workspace, 'rev-parse', '--absolute-git-dir')
  const head = git(workspace, 'rev-parse', 'HEAD')
  return { root, workspace, gitDir, head, config: { workspace, branch: 'candidate', gitDir, head } }
}

function agentFor(workspace, cancel = () => {}, id = 'fixture', events = [], preset = 'standard') {
  return { ctx: { preset }, session: { id, header: { cwd: workspace, agentPreset: preset },
    snapshotEvents: () => events }, status: 'running', cancel }
}

function flowFor(h, agent = agentFor(h.workspace, h.cancel)) {
  const enter = async () => ({ kind: 'enter' })
  return { agent, enter, admit: (turn, decision = enter) => h.handlers.get('agent/pre-step')({ agent, turn }, decision),
    end: (turn, reason = { kind: 'stop' }) => h.handlers.get('session/event')(agent.session,
      { type: 'turn/end', data: { turn, reason } }) }
}

const changeGoal = (h, agent, operation, ref) => h.handlers.get('goal/changed')({ agent, change: { operation, ref } })
const flushSession = (h, agent) => h.handlers.get('session/flush')(agent.session)
const settleGoal = (h, agent, operation) => {
  h.setInitiator(agent)
  h.setGoal({ id: 'goal-1', revision: 2, phase: operation === 'complete' ? 'complete' : 'blocked' })
  changeGoal(h, agent, operation, { id: 'goal-1', revision: 2 })
}
const sessionGuard = h => h.guards[0]
const wrapupMessage = kind => ({ role: 'user', source: { kind: 'tool-goal', form: 'notice',
  summary: 'complete: test' }, content: [{ type: 'text', text: `<${kind}>\nObjective: "test"\n` }] })

function sessionHarness(t, { seconds = 900, failSettlement = false, goal, terminals = [],
  repo = repository(t), stopPath = path.join(repo.root, 'stopped'), lockRef = false,
  live, worker, agentPresets, spillRoot, integrationCommit, science, validatorDrift } = {}) {
  const evidence = path.join(repo.root, 'evidence')
  fs.mkdirSync(evidence, { recursive: true })
  if (lockRef) fs.writeFileSync(path.resolve(repo.gitDir, '../../refs/heads/candidate.lock'), '')
  const recordPath = path.join(path.dirname(stopPath),
    `launch-${path.basename(stopPath).replace(/^stopped-/, '')}.json`)
  const launchFacts = { id: path.basename(stopPath).replace(/^stopped-/, ''),
    candidate: { path: repo.workspace, branch: 'candidate', head: repo.head },
    validator: { path: VALIDATOR, commit: COMMIT },
    envelope: { minutes: 30, deadline: '2026-12-16T12:00:00Z', live: false, ceiling: 54448 },
    locations: { evidence, home: repo.root, sessions: path.join(repo.root, 'sessions') },
    ...(science ? { science } : {}),
    disposition: 'awaiting_submission' }
  fs.writeFileSync(recordPath, JSON.stringify(launchFacts, null, 2) + '\n')
  let currentGoal = goal
  const disposers = [], handlers = new Map(), guards = [], waits = [], spawned = [], jobs = []
  const mounted = new Map()
  let disarmed = 0, cancelled = 0, initiator
  const blocked = []
  const policy = { mode: 'workspace-write', workspaceRoot: repo.workspace }
  const services = {
    sandboxPolicy: { resolve: () => policy },
    sandbox: { confine: async argv => ({ argv }) },
    subprocess: { spawn(spec) {
      spawned.push(spec)
      const exit = deferred()
      waits.push(() => exit.resolve(!failSettlement))
      const handle = { done: Promise.resolve({ exitCode: 0, signal: null }),
        collected: { stdout: stream('{}'), stderr: stream('') },
        waitForExit: () => { spec.called = (spec.called ?? 0) + 1; return exit.promise } }
      return worker ? { ...handle, ...worker(spec) } : handle
    } },
    jobs: {
      list: () => jobs.filter(job => job.finishedAt === undefined),
      kill: id => { const job = jobs.find(item => item.id === id); if (job) job.killed = true },
      wait: async id => { const job = jobs.find(item => item.id === id); if (job) job.finishedAt = Date.now() },
    },
    terminals: { list: () => terminals },
    ...(spillRoot ? { spillStore: { root: spillRoot } } : {}),
    ...(agentPresets === null ? {} : { agentPresets: agentPresets ?? {
      composedPreset: agentCtx => agentCtx?.preset,
      presetForSession: session => session?.header?.agentPreset ?? null,
    } }),
  }
  let nativeFlushFailure, nativeFlushGate, pluginFlush, flushes = 0
  const sessions = { flush: async session => {
    flushes += 1
    const plugin = Promise.resolve().then(() => handlers.get('session/flush')(session))
    pluginFlush = plugin
    const results = await Promise.allSettled([
      (async () => { if (nativeFlushGate) await nativeFlushGate
        if (nativeFlushFailure) throw nativeFlushFailure })(),
      plugin])
    const failed = results.find(result => result.status === 'rejected')
    if (failed) throw failed.reason
    return true
  } }
  const ctx = { logger: { info() {}, error() {} }, effect: fn => { disposers.push(fn()) },
    get: name => services[name],
    tools: { register: definition => { mounted.set(definition.name, definition); return () => {} },
      executable: name => mounted.get(name),
      guard: fn => { guards.push(fn); return () => {} } },
    goals: { disarm: () => { disarmed += 1 }, get: () => currentGoal,
      block: (agent, ref, reason) => {
        blocked.push({ agent, ref, reason })
        currentGoal = { ...currentGoal, phase: 'blocked', revision: currentGoal.revision + 1,
          blockedReason: reason }
        handlers.get('goal/changed')?.({ agent, change: { operation: 'block', ref } })
        return currentGoal
      } },
    agents: { currentInitiator: () => initiator },
    sessions,
    on: (name, handler) => handlers.set(name, handler) }
  t.after(() => { for (const dispose of disposers.reverse()) dispose?.() })
  const api = apply(ctx, { python: PYTHON, infra: INFRA, validator: VALIDATOR, validatorCommit: COMMIT,
    evidenceRoot: evidence, researchCorpus: path.join(repo.root, 'corpus'),
    diagnostics: [], acquisitionPattern: 'dsh-trace-[a-z0-9_]{8}',
    qualifierEnvironment: { PATH: '/usr/bin:/bin', HOME: repo.root, TMPDIR: repo.root },
    ...(live ? { live } : {}),
    native: { workspace: repo.workspace, branch: 'candidate', gitDir: repo.gitDir, head: repo.head,
      deadline: String(Date.now() / 1000 + seconds), stopPath, integrationCommit, science,
      ...(validatorDrift ? { validatorDrift } : {}) } })
  return { ...repo, repo, api, handlers, guards, spawned, jobs, policy, runtime: services.subprocess, mounted,
    sessions, pluginFlush: () => pluginFlush,
    launch: () => JSON.parse(fs.readFileSync(recordPath, 'utf8')),
    flushes: () => flushes, recordPath, launchFacts, stopPath, blocked: () => blocked,
    setGoal: value => { currentGoal = value }, setInitiator: value => { initiator = value },
    setNativeFlushFailure: error => { nativeFlushFailure = error },
    setNativeFlushGate: gate => { nativeFlushGate = gate },
    disarmed: () => disarmed, cancelled: () => cancelled, cancel: () => { cancelled += 1 },
    finishWriters: () => waits.forEach(finish => finish()) }
}

async function enteredSession(t, options = {}) {
  const h = sessionHarness(t, options)
  const flow = flowFor(h)
  assert.equal((await flow.admit(1)).kind, 'enter')
  return { h, flow, ...flow }
}

const resolveScope = { entry: '0x15ece13', caller: '0xed7926',
  invocations: { gl: 1, 'gl-live': 1, 'metal-live': 1 } }
const resolveQuestion = { action: 'open', question: 'Does resolve preserve its destination header?',
  scope: resolveScope, effects: ['resolve-header-preservation'] }

function resolveResult(left, right, fields = {}) {
  const observation = mode => ({ entry: resolveScope.entry, caller: resolveScope.caller,
    invocation: 1, mode, acquisition: `retained-${mode}`, library_sha256: mode,
    observation_sha256: `observation-${mode}`, executable_sha256: 'exe' })
  return { disposition: 'exact', effects: resolveQuestion.effects, source: { head: COMMIT },
    identity: { reference: observation(left), candidate: observation(right),
      comparator_source: { head: COMMIT }, contract_sha256: 'contract' }, ...fields }
}

test('scientific progress retains dependencies and evaluates scoped effect evidence', () => {
  let saved
  const science = scientificProgress(null, value => { saved = structuredClone(value) })
  const { id } = science.progress(resolveQuestion).active
  const proof = () => true
  const advance = { action: 'advance', id }, settle = { action: 'settle', id, dossier: 'resolve dossier' }
  assert.equal(science.progress(resolveQuestion).active.id, id)
  const dependency = science.progress({ ...resolveQuestion, action: 'depend', id,
    reason: 'Retained trace identifies the source attachment', scope: { ...resolveScope, entry: '0x123' },
    effects: ['attachment', 'resolve-header-preservation'] })
  const nested = science.progress({ ...resolveQuestion, action: 'depend', id: dependency.active.id,
    reason: 'Sub-dependency establishes texture storage', scope: { ...resolveScope, entry: '0x456' },
    effects: ['storage'] })
  const scoped = (target, entry, effects, tag) => (left, right, args = {}, fields = {}) => {
    const result = resolveResult(left, right, { effects, ...fields })
    for (const item of [result.identity.reference, result.identity.candidate]) {
      item.entry = entry
      item.acquisition += tag
    }
    return science.observe(target, args, result, true)
  }
  const sub2 = scoped(nested.active.id, '0x456', ['storage'], '-nested')
  sub2('gl', 'gl-live')
  assert.equal(science.progress({ action: 'advance', id: nested.active.id }, proof).ok, true)
  sub2('gl', 'metal-live')
  sub2('gl-live', 'metal-live')
  assert.equal(science.progress({ ...settle, id: nested.active.id }, proof).active.id, dependency.active.id)
  const sub = scoped(dependency.active.id, '0x123', ['attachment', 'resolve-header-preservation'], '-dependency')
  const depDiscrepancy = scoped(dependency.active.id, '0x123', [], '-dep-bad')('gl', 'gl-live', {}, { disposition: 'divergent' })
  const depResolver = sub('gl', 'gl-live', { supersedes: [depDiscrepancy], reason: 'Fixed attachment' })
  assert.equal(science.progress({ action: 'advance', id: dependency.active.id }, proof).ok, true)
  sub('gl', 'metal-live')
  sub('gl-live', 'metal-live')
  assert.equal(science.progress({ ...settle, id: dependency.active.id }, proof).active.id, id)
  // Dependency effects with the same name cannot satisfy the parent's own scope.
  assert.equal(science.progress(advance, proof).ok, false)

  const og = resolveResult('gl', 'gl-live')
  const mismatch = structuredClone(og)
  mismatch.identity.candidate.acquisition += '-other'
  mismatch.disposition = 'divergent'
  mismatch.findings = ['destination copy omitted']
  const discrepancy = science.observe(id, {}, mismatch, true)
  // Parent comparison cannot supersede a dependency's discrepancy.
  science.observe(id, { supersedes: [depDiscrepancy], reason: 'Wrong question' }, og, true)
  assert.match(science.progress(advance, item => item.id !== depResolver).missing.join(' '), new RegExp(depDiscrepancy))
  assert.match(science.progress(advance, proof).missing.join(' '), new RegExp(discrepancy))
  const resolver = science.observe(id, { supersedes: [discrepancy], reason: 'Matched the corrected resource' }, og, true)
  const alternate = structuredClone(og)
  alternate.identity.candidate.acquisition += '-alternate'
  science.observe(id, {}, alternate, true)
  assert.match(science.progress(advance, item => item.id !== resolver).missing.join(' '), new RegExp(discrepancy))
  const shifted = { ...resolveScope, invocations: { ...resolveScope.invocations, 'metal-live': 2 } }
  assert.equal(science.progress({ ...advance, scope: shifted, reason: 'M starts one invocation earlier' }, proof).ok, true)
  const extended = science.progress({ ...settle, effects: ['resolve-copy'] }, proof)
  assert.equal(extended.ok, false)
  assert.ok(extended.missing.includes('O/G needs resolve-copy'))
  assert.ok(!extended.missing.some(item => item === 'O/G needs resolve-header-preservation'))
  const negative = { ...mismatch, artifact: '.build/negative.json', failed_effects: ['resolve-copy'] }
  const unrelated = structuredClone(negative)
  for (const item of [unrelated.identity.reference, unrelated.identity.candidate]) item.entry = '0x123'
  const badEntry = structuredClone(negative); badEntry.identity.candidate.entry = '0x123'
  assert.equal(science.observe(id, { control: true }, badEntry, false), undefined)
  assert.equal(science.observe(id, { control: true }, { ...negative, findings: [] }, false), undefined)
  let control = science.observe(id, { control: true }, unrelated, false)
  const compare = (left, right) => {
    const result = resolveResult(left, right, { effects: ['resolve-header-preservation', 'resolve-copy'] })
    if (right === 'metal-live') result.identity.candidate.invocation = 2
    science.observe(id, {}, { ...result, effects: resolveQuestion.effects }, true)
    science.observe(id, { controls: control }, result, false)
  }
  compare('gl', 'gl-live')
  assert.equal(science.progress(advance, proof).ok, false)
  control = science.observe(id, { control: true }, { ...negative, failed_effects: ['other-effect'] }, false)
  compare('gl', 'gl-live')
  assert.equal(science.progress(advance, proof).ok, false)
  control = science.observe(id, { control: true }, negative, false)
  compare('gl', 'gl-live')
  assert.equal(science.progress(advance, proof).ok, true)
  compare('gl-live', 'metal-live')
  compare('gl', 'metal-live')
  assert.match(science.progress(settle, item => item.question !== dependency.active.id).missing.join(' '), /attachment/)
  // Revisiting a dependency preserves sibling/nested dependencies without duplicating their results.
  const revisit = science.progress({ ...resolveQuestion, action: 'depend', id,
    reason: 'Re-verify attachment after change', scope: { ...resolveScope, entry: '0x123' }, effects: ['attachment'] })
  assert.equal(revisit.active.id, dependency.active.id)
  assert.equal(science.progress({ action: 'advance', id: revisit.active.id }, proof).ok, true)
  assert.equal(science.progress({ ...settle, id: revisit.active.id }, proof).active.id, id)
  assert.equal(science.records().filter(item => item.question === nested.active.id).length, 3)
  assert.equal(science.progress(advance, proof).ok, true)
  const settled = science.progress(settle, proof)
  assert.equal(settled.settlement.provenance, 'provisional')
  assert.ok(settled.settlement.evidence.every(item => !('observations' in item) && !('keys' in item)))
  assert.ok(saved.settlement.results.every(item => Array.isArray(item.observations) && Array.isArray(item.keys)))
  assert.equal(scientificProgress(saved, () => {}).progress(resolveQuestion, proof).ok, true)
  const nextState = structuredClone(saved)
  const staleProgress = scientificProgress(nextState, value => { Object.assign(nextState, value) })
  staleProgress.reconcile(() => false)
  assert.equal(nextState.settlement.id, id)
  assert.ok(nextState.settlement.invalidated.length > 0)
  const openedAfterStale = staleProgress.progress(resolveQuestion)
  assert.equal(openedAfterStale.ok, true)
  assert.notEqual(openedAfterStale.active.id, id)
  assert.equal(openedAfterStale.active.stage, 'og')

  // Deferring records the acquisition limit without crediting correspondence or unlocking Metal.
  const deferSaved = {}
  const def = scientificProgress(null, value => { deferSaved.state = structuredClone(value) })
  const rootId = def.progress(resolveQuestion).active.id
  assert.equal(def.progress({ action: 'defer', id: rootId }).ok, false)
  assert.equal(def.progress({ action: 'defer', id: rootId, reason: 'Tail-jump caller' }).ok, false)
  const childId = def.progress({ ...resolveQuestion, action: 'depend', id: rootId,
    reason: 'Check child caller', scope: { ...resolveScope, entry: '0x789' }, effects: ['child-effect'] }).active.id
  const deferChild = def.progress({ action: 'defer', id: childId,
    reason: 'Child caller outside current domain', dossier: 'docs/child.md' })
  assert.deepEqual([deferChild.ok, deferChild.active.id, deferChild.active.stage], [true, rootId, 'og'])
  assert.equal(deferChild.active.dependencies, undefined)
  assert.equal(def.progress({ action: 'admit' }, proof).ok, false)
  const deferRoot = def.progress({ action: 'defer', id: rootId,
    reason: 'Tail-jump caller unreachable in 120s', dossier: 'docs/root.md' })
  assert.deepEqual([deferRoot.ok, deferRoot.active, deferRoot.deferred.id], [true, null, rootId])
  assert.equal(def.progress({ action: 'admit' }, proof).ok, false)
  const recovered = scientificProgress(deferSaved.state, () => {})
  assert.equal(recovered.current(), undefined)
  assert.equal(deferSaved.state.deferred.length, 2)
  assert.equal(recovered.progress({ ...resolveQuestion, scope: { ...resolveScope, entry: '0xabc' } }).ok, true)
  const typo = scientificProgress(null, () => {}, { [resolveScope.entry]: ['known-a'] })
  const warned = typo.progress({ ...resolveQuestion, effects: ['legacy-typo'] })
  assert.equal(warned.ok, true)
  assert.match(warned.warnings?.[0] ?? '', /legacy-typo.*known-a/)
  const typoId = warned.active.id
  assert.equal(typo.progress({ action: 'advance', id: typoId, effects: [], replace_effects: true, reason: 'empty' }).ok, false)
  assert.equal(typo.progress({ action: 'advance', id: typoId, effects: ['known-a'], replace_effects: true }).ok, false)
  assert.equal(typo.progress({ ...resolveQuestion, effects: ['known-a'], replace_effects: true, reason: 'on open' }).ok, false)
  const replaced = typo.progress({ action: 'advance', id: typoId, effects: ['known-a'], replace_effects: true, reason: 'fix typo' })
  assert.deepEqual(replaced.active.effects, ['known-a'])
  assert.equal(replaced.warnings, undefined)
  // Refuse to drop recognized outstanding obligations merely to reduce scope.
  const guarded = scientificProgress(null, () => {}, { [resolveScope.entry]: ['known-a', 'known-b'] })
  const guardedId = guarded.progress({ ...resolveQuestion, effects: ['known-a', 'known-b'] }).active.id
  const refused = guarded.progress({ action: 'advance', id: guardedId, effects: ['known-a'],
    replace_effects: true, reason: 'drop outstanding effect' })
  assert.equal(refused.ok, false)
  assert.deepEqual(refused.active.effects, ['known-a', 'known-b'])
  // Refuse to remove an unrecognized effect represented in retained evidence.
  const represented = scientificProgress(null, () => {}, { [resolveScope.entry]: ['known-a'] })
  const representedId = represented.progress({ ...resolveQuestion, effects: ['candidate-only'] }).active.id
  represented.observe(representedId, {}, resolveResult('gl', 'gl-live', { effects: ['candidate-only'] }), true)
  assert.equal(represented.progress({ action: 'advance', id: representedId, effects: ['known-a'],
    replace_effects: true, reason: 'drop represented effect' }).ok, false)
  assert.deepEqual(represented.current().effects, ['candidate-only'])
  // Scope corrections cannot bypass protection of previously recognized obligations.
  const shared = { '0x11': ['effect-a'], '0x22': ['effect-b'] }
  const scopeA = { ...resolveScope, entry: '0x11' }
  const scopeB = { ...resolveScope, entry: '0x22' }
  const simultaneous = scientificProgress(null, () => {}, shared)
  const simultaneousId = simultaneous.progress({
    ...resolveQuestion, scope: scopeA, effects: ['effect-a'],
  }).active.id
  assert.equal(simultaneous.progress({
    action: 'advance', id: simultaneousId, scope: scopeB, effects: ['effect-b'],
    replace_effects: true, reason: 'retarget and rename',
  }).ok, false)
  assert.equal(simultaneous.current().scope.entry, '0x11')
  assert.deepEqual(simultaneous.current().effects, ['effect-a'])
  const separate = scientificProgress(null, () => {}, shared)
  const separateId = separate.progress({
    ...resolveQuestion, scope: scopeA, effects: ['effect-a'],
  }).active.id
  assert.equal(separate.progress({
    action: 'advance', id: separateId, scope: scopeB, reason: 'retarget',
  }).ok, false)
  assert.equal(separate.current().scope.entry, '0x22')
  assert.equal(separate.progress({
    action: 'advance', id: separateId, effects: ['effect-b'],
    replace_effects: true, reason: 'rename after retarget',
  }).ok, false)
  assert.deepEqual(separate.current().effects, ['effect-a'])
  // Without a reviewed inventory, removal cannot be established as a name correction.
  const unreviewed = scientificProgress(null, () => {})
  const unreviewedId = unreviewed.progress({ ...resolveQuestion, effects: ['typo'] }).active.id
  assert.equal(unreviewed.progress({ action: 'advance', id: unreviewedId, effects: ['known-a'],
    replace_effects: true, reason: 'cannot verify' }).ok, false)
  // Advisory check still allows genuinely new candidate-side effects without blocking.
  const custom = typo.progress({ action: 'advance', id: typoId, effects: ['known-a', 'candidate-new'], replace_effects: true, reason: 'add candidate effect' })
  assert.deepEqual(custom.active.effects, ['known-a', 'candidate-new'])
  assert.match(custom.warnings?.[0] ?? '', /candidate-new/)
  // Valid recorded evidence survives effect-name correction.
  const keepEvidence = scientificProgress(null, () => {}, { [resolveScope.entry]: ['resolve-arguments'] })
  const keId = keepEvidence.progress({ ...resolveQuestion, effects: ['typo'] }).active.id
  keepEvidence.observe(keId, {}, resolveResult('gl', 'gl-live', { effects: ['resolve-arguments'] }), true)
  const corrected = keepEvidence.progress({ action: 'advance', id: keId, effects: ['resolve-arguments'], replace_effects: true, reason: 'typo' }, proof)
  assert.deepEqual([corrected.ok, corrected.active.stage, corrected.active.effects], [true, 'metal', ['resolve-arguments']])
  const clean = scientificProgress(null, () => {}, { [resolveScope.entry]: ['known-a'] }).progress({
    ...resolveQuestion, effects: ['known-a'],
  })
  assert.equal(clean.warnings, undefined)
})

test('settling a new root investigation reports the replaced O/G-only settlement', () => {
  const proof = () => true
  const science = scientificProgress(null, () => {})
  const first = science.progress(resolveQuestion).active.id
  science.observe(first, {}, resolveResult('gl', 'gl-live'), true)
  const settledOg = science.progress({ action: 'settle', id: first, og_only: true,
    dossier: 'docs/og-first.md' }, proof)
  assert.equal(settledOg.ok, true)
  const rejected = () => false
  rejected.reason = () => 'comparator changed'
  science.reconcile(rejected)
  assert.ok(science.settlement().invalidated.length > 0)
  const secondScope = { ...resolveScope, entry: '0xabc' }
  const opened = science.progress({ ...resolveQuestion, question: 'Unrelated O/G/M gap?',
    scope: secondScope, effects: ['unrelated-effect'] })
  assert.equal(opened.ok, true)
  const second = opened.active.id
  const observation = (left, right) => {
    const result = resolveResult(left, right, { effects: ['unrelated-effect'] })
    for (const item of [result.identity.reference, result.identity.candidate]) {
      item.entry = secondScope.entry; item.acquisition += '-second'
    }
    return result
  }
  science.observe(second, {}, observation('gl', 'gl-live'), true)
  assert.equal(science.progress({ action: 'advance', id: second }, proof).ok, true)
  science.observe(second, {}, observation('gl', 'metal-live'), true)
  science.observe(second, {}, observation('gl-live', 'metal-live'), true)
  const settledOgm = science.progress({ action: 'settle', id: second,
    dossier: 'docs/ogm-second.md' }, proof)
  assert.deepEqual([settledOgm.ok, settledOgm.settlement.correspondence], [true, 'ogm'])
  assert.match(settledOgm.detail, /preserve any material unresolved obligations/)
  assert.deepEqual(settledOgm.replaced_settlement, {
    id: first, correspondence: 'og', metal_correspondence: 'unestablished',
    scope: { ...resolveScope },
    effects: ['resolve-header-preservation'], dossier: 'docs/og-first.md',
    result_count: 1,
    invalidated: ['O/G needs resolve-header-preservation'],
    rejection_reasons: ['comparator changed'],
  })
  assert.deepEqual([science.settlement().id, science.settlement().invalidated], [second, undefined])
})

test('reviewed GPU effects enter the existing scientific progression state', async t => {
  const gpuEffect = {
    evidence: 'gpu', disposition: 'exact', findings: [], effects: ['presented-frame-pixels'],
    input_differences: {},
    identity: {
      reference: { entry: '0x15ea6cb', caller: '0x149db0e', effect_occurrence: 1,
        invocation: null, invocation_kind: 'effect', mode: 'gl',
        acquisition: 'o', observation_sha256: 'oa', executable_sha256: 'exe' },
      candidate: { entry: '0x15ea6cb', caller: '0x149db0e', effect_occurrence: 1,
        invocation: null, invocation_kind: 'effect', mode: 'gl-live',
        acquisition: 'g', observation_sha256: 'og', executable_sha256: 'exe' },
    },
  }
  let diagnostic = false
  const worker = spec => {
    if (spec.argv.includes('tools.compare'))
      return settledWorker({ exact: true, status: 'exact', pixels: 2,
        mismatched_pixels: 0, comparator_revision: COMMIT,
        gpu_effect: diagnostic ? { ...gpuEffect, disposition: 'incomparable',
          effects: [], input_correspondence: 'unestablished',
          findings: ['the GPU observations do not establish corresponding rendering inputs'] }
          : gpuEffect },
      { exitCode: 0, signal: null })()
    const index = spec.argv.indexOf('--progress')
    if (index >= 0) {
      const plan = JSON.parse(spec.argv[index + 1])
      return settledWorker({ disposition: 'exact',
        applicable: plan.records.map(record => record.id), rejected: {} },
      { exitCode: 0, signal: null })()
    }
    return settledWorker({}, { exitCode: 0, signal: null })()
  }
  const { h, agent } = await enteredSession(t, { integrationCommit: COMMIT, worker })
  const invoke = (name, args) => h.mounted.get(name).execute(args, { agent })
  const scope = { entry: '0x15ea6cb', caller: '0x149db0e',
    effect_occurrences: { gl: 1, 'gl-live': 1, 'metal-live': 1 } }
  const opened = await invoke('eu4_progress', { action: 'open',
    question: 'Does the presented GPU frame correspond?', scope,
    effects: ['presented-frame-pixels'] })
  assert.equal(opened.ok, true, JSON.stringify(opened))
  const reference = 'dsh-trace-original/frame-0-pre.bgra'
  const actual = 'dsh-trace-candidat/frame-1-present.bgra'
  for (const relative of [reference, actual]) {
    const file = path.join(h.root, 'evidence', 'research', relative)
    fs.mkdirSync(path.dirname(file), { recursive: true })
    fs.writeFileSync(file, 'image')
  }
  const compared = await invoke('eu4_compare', {
    reference: 'evidence:' + reference, actual: 'evidence:' + actual })
  assert.equal(compared.exact, true)
  assert.deepEqual(compared.gpu_effect, gpuEffect)
  assert.equal(typeof compared.id, 'string')
  diagnostic = true
  const diagnosticResult = await invoke('eu4_compare', {
    reference: 'evidence:' + reference, actual: 'evidence:' + actual })
  assert.match(diagnosticResult.progression, /Diagnostic only/)
  assert.equal(diagnosticResult.id, undefined)
  diagnostic = false
  const active = (await invoke('eu4_progress', { action: 'advance', id: opened.active.id }))
  assert.equal(active.ok, true, JSON.stringify(active))
  assert.equal(active.active.stage, 'metal')
  assert.ok(active.active.results.some(record => record.id === compared.id &&
    record.effects.includes('presented-frame-pixels')))
})

test('scientific tooling routes reviewed comparisons and refuses normal Metal before O/G', async t => {
  const assertLosslessJson = value => {
    assert.notEqual(value, undefined)
    if (Array.isArray(value)) for (const item of value) assertLosslessJson(item)
    else if (value && typeof value === 'object') for (const v of Object.values(value)) assertLosslessJson(v)
  }
  let applicable = true, contradict = false, outOfScope = false
  const worker = spec => {
    const index = spec.argv.indexOf('--progress')
    if (spec.argv.includes('tools.capture')) return settledWorker({ ok: true, mode: 'gl',
      operational: { ok: true, settled: true, problems: [] } }, { exitCode: 0, signal: null })()
    const obs = resolveResult('gl', 'gl-live', { disposition: contradict && spec.cwd === INFRA ? 'divergent' : 'exact' })
    if (outOfScope) obs.identity.reference.entry = '0x999'
    return settledWorker(index < 0 ? obs :
      { disposition: 'exact',
        applicable: JSON.parse(spec.argv[index + 1]).records.filter(() => applicable).map(record => record.id),
        rejected: applicable ? {} : Object.fromEntries(JSON.parse(spec.argv[index + 1]).records.map(r => [r.id, 'gl-live library SHA differs from current build'])) },
    { exitCode: 0, signal: null })()
  }
  const { h, agent } = await enteredSession(t, { integrationCommit: COMMIT, worker,
    live: { capture: captureFixture({ exe: ['/exe', 'e'], library: ['/obs', 'o'] }) } })
  const invoke = (name, args) => h.mounted.get(name).execute(args, { agent })
  const opened = await invoke('eu4_progress', resolveQuestion)
  assertLosslessJson(opened)
  const { active } = opened
  const step = () => h.handlers.get('agent/pre-step')({ agent, turn: 1 }, async () => ({ kind: 'enter', messages: [] }))
  assert.match((await step()).messages[0].content[0].text, /destination header/)
  assert.equal((await step()).messages.length, 0)
  h.handlers.get('session/event')(agent.session, { type: 'compaction/end' })
  assert.match((await step()).messages[0].content[0].text, /destination header/)
  assert.match(sessionGuard(h)({ agent, name: 'update_goal', arguments: { action: 'complete' } }), /Settle/)
  for (const name of ['dsh-trace-original', 'dsh-trace-candidat'])
    fs.mkdirSync(path.join(h.launchFacts.locations.evidence, 'research', name), { recursive: true })
  const comparison = { reference: 'evidence:dsh-trace-original',
    candidate: 'evidence:dsh-trace-candidat', out: '.build/differential' }
  await assert.rejects(invoke('eu4_live_compare', { ...comparison, out: undefined, reviewed: true, control: true }),
    /candidate comparator/)
  for (const choice of [{ mode: 'gl' }, { mode: 'gl-live', site: 'all' }])
    assert.equal((await invoke('eu4_capture', { ...choice, selection: { frames: 1 } })).ok, true)
  assert.equal(h.spawned.at(-1).argv.includes('acquire-gl'), true)
  h.spawned.length = 0
  outOfScope = true
  const unrecorded = await invoke('eu4_live_compare', { ...comparison, out: undefined, reviewed: true })
  assertLosslessJson(unrecorded)
  assert.equal('id' in unrecorded, false)
  outOfScope = false; h.spawned.length = 0
  assertLosslessJson(await invoke('eu4_live_compare', comparison))
  assert.deepEqual(h.spawned.map(spec => spec.cwd), [h.workspace, INFRA])
  assert.ok(!h.spawned[1].argv.includes('--out'))
  const advance = { action: 'advance', id: active.id }
  const advanced = await invoke('eu4_progress', advance)
  assertLosslessJson(advanced)
  assert.equal(advanced.ok, true)
  const resumed = await enteredSession(t, { repo: h.repo, integrationCommit: COMMIT, science: h.launch().science,
    stopPath: path.join(h.root, 'stopped-next'), worker })
  assert.equal((await resumed.h.mounted.get('eu4_progress').execute(advance, { agent: resumed.agent })).ok, true)
  const invalidated = await invoke('eu4_progress', { ...advance, changed: 'gl', reason: 'G changed' })
  assert.equal(invalidated.ok, false)
  assert.deepEqual(invalidated.active.results, [])
  assert.match(invalidated.detail, /Record fresh comparisons, then retry without changed/)
  await invoke('eu4_live_compare', { ...comparison, out: '.build/fresh-comparison' })
  assert.equal((await invoke('eu4_progress', advance)).ok, true)
  applicable = false
  const blockedProgress = await invoke('eu4_progress', advance)
  assert.equal(blockedProgress.ok, false)
  assert.match(blockedProgress.active.results[0].inapplicable, /gl-live library SHA/)
  await assert.rejects(invoke('eu4_trace', { mode: 'metal-live' }), /O\/G/)
  assert.equal(h.launch().science.questions[0].stage, 'og')
  contradict = true
  const result = await invoke('eu4_live_compare', comparison)
  assert.deepEqual([result.disposition, result.reviewed.disposition], ['exact', 'divergent'])
  const deferred = await invoke('eu4_progress', { action: 'defer', id: active.id,
    reason: 'Unreachable tail-jump', dossier: 'docs/knowledge/gfx/draw/_GfxDraw.md' })
  assertLosslessJson(deferred)
  assert.deepEqual([deferred.ok, deferred.active], [true, null])
  await assert.rejects(invoke('eu4_trace', { mode: 'metal-live' }), /Advance current O\/G/)
  assert.equal((await invoke('eu4_progress', { ...resolveQuestion, scope: { ...resolveScope, entry: '0xabc' } })).ok, true)
  h.finishWriters(); resumed.h.finishWriters()
})

test('the owner guard checks registration order, availability and job tools', async t => {
  const spillBase = path.join(scratch(t), 'dsh-spill-test')
  const { h, flow } = await enteredSession(t, { goal: { id: 'goal-1', revision: 1, phase: 'active' },
    spillRoot: spillBase, live: { capture: captureFixture() } })
  assert.equal(h.guards.length, 1, 'the session guard is the one authoritative admission guard')
  const guard = sessionGuard(h)
  const check = (name, args = {}) => guard({ agent: flow.agent, name, arguments: args })
  h.policy.mode = 'danger-full-access'; assert.match(check('bash'), /confined/)
  h.policy.mode = 'workspace-write'; h.policy.additionalWritableRoots = ['/tmp']
  assert.match(check('bash'), /confined/); delete h.policy.additionalWritableRoots
  assert.equal(check('bash', { run_in_background: true }), undefined)
  assert.match(check('read', { run_in_background: true }), /background/)
  for (const name of ['eu4_replay', 'eu4_capture', 'eu4_live_compare',
    'job_list', 'job_output', 'job_kill']) assert.equal(check(name), undefined)
  for (const blocked of ['skill', 'subagent', 'workflow', 'web_search', 'present', 'todo_write']) {
    assert.match(check(blocked), /confined foreground tools/)
  }
  const researchDir = path.join(h.repo.root, 'evidence', 'research')
  const workloadsDir = path.join(h.repo.root, 'evidence', 'workloads')
  fs.mkdirSync(researchDir, { recursive: true }); fs.mkdirSync(workloadsDir, { recursive: true })
  fs.writeFileSync(path.join(researchDir, 'note.json'), '{}')
  fs.writeFileSync(path.join(workloadsDir, 'protected.json'), '{}')
  fs.symlinkSync(workloadsDir, path.join(h.workspace, 'escape-link'))
  for (const [tool, args] of [['read', { file_path: 'AGENTS.migration.md' }],
    ['read', { file_path: 'missing-in-workspace.txt' }],
    ['grep', { pattern: 'foo' }], ['glob', { pattern: '*.md' }]]) {
    assert.equal(check(tool, args), undefined)
  }
  for (const [tool, args] of [
    ['read', { file_path: path.join(researchDir, 'note.json') }],
    ['grep', { pattern: 'foo', path: researchDir }],
    ['grep', { pattern: 'x', path: path.join(h.repo.root, 'evidence') }], ['grep', { pattern: 'x', path: workloadsDir }],
    ['read', { file_path: path.join(workloadsDir, 'protected.json') }], ['read', { file_path: '~/Documents/logs/system.log' }],
    ['read', { file_path: '../outside.txt' }], ['read', { file_path: 'escape-link/protected.json' }],
    ['read', { file_path: 'escape-link/../workloads/protected.json' }],
    ['read_image', { file_path: path.join(workloadsDir, 'protected.json') }], ['glob', { pattern: '*', path: h.repo.root }]]) {
    assert.match(check(tool, args), /inside the candidate workspace/, `${tool} ${JSON.stringify(args)}`)
  }
  assert.match(check('write', { file_path: '.git' }), /metadata/)
  assert.match(check('apply_patch', { input: '*** Begin Patch\n*** Delete File: .git\n*** End Patch' }), /metadata/)
  for (const doc of ['AGENTS.md', 'docs/budget.md', 'docs/assessment/README.md', 'docs/plans/stage.md']) {
    assert.match(check('read', { file_path: doc }), /harness-development documentation/)
    assert.match(check('grep', { pattern: 'x', path: doc }), /harness-development documentation/)
    assert.match(check('write', { file_path: doc }), /harness-development docs/)
  }
  const ownSpill = path.join(spillBase, `session-${createHash('sha256').update(flow.agent.session.id).digest('hex').slice(0, 12)}`)
  const otherSpill = path.join(spillBase, 'session-000000000000')
  fs.mkdirSync(ownSpill, { recursive: true }); fs.mkdirSync(otherSpill, { recursive: true })
  const spillFile = path.join(ownSpill, 'abc123-bash.txt')
  const foreignSpill = path.join(otherSpill, 'abc123-bash.txt')
  fs.writeFileSync(spillFile, 'spilled output\n'); fs.writeFileSync(foreignSpill, 'foreign\n')
  fs.symlinkSync(path.join(workloadsDir, 'protected.json'), path.join(ownSpill, 'escape.txt'))
  assert.equal(check('read', { file_path: spillFile }), undefined)
  assert.equal(check('grep', { pattern: 'spilled', path: spillFile }), undefined)
  for (const [tool, args] of [
    ['read', { file_path: foreignSpill }], ['read', { file_path: path.join(ownSpill, 'escape.txt') }],
    ['read', { file_path: path.join(ownSpill, '../session-000000000000/abc123-bash.txt') }],
    ['read_image', { file_path: spillFile }], ['glob', { pattern: '*', path: ownSpill }]]) {
    assert.match(check(tool, args), /inside the candidate workspace/, `${tool} ${JSON.stringify(args)}`)
  }
  fs.unlinkSync(path.join(h.workspace, 'escape-link'))
  assert.equal(check('read', { file_path: 'docs/status.md' }), undefined)
  write(h.workspace, 'validation/function_compare.py', '# modified\n')
  assert.ok((await h.api.modifiedPaths()).has('validation/function_compare.py'))
  flow.end(1); h.finishWriters(); await flushSession(h, flow.agent)
  assert.ok((await h.api.modifiedPaths()).has('validation/function_compare.py'))
  assert.equal((await flow.admit(2)).kind, 'enter')
  write(h.workspace, 'docs/budget.md', '# blocked\n')
  await assert.rejects(checkpoint(h.config, 'bad', git(h.workspace, 'rev-parse', 'HEAD')), /outside the admitted scope/)
  fs.unlinkSync(path.join(h.workspace, 'docs/budget.md'))
  const other = agentFor(h.workspace, () => {}, 'other')
  assert.match(guard({ agent: other, name: 'eu4_research', arguments: {} }), /closed admission/)
  assert.equal(h.blocked().length, 0)
  const closed = sessionHarness(t)
  assert.match(sessionGuard(closed)({ agent: agentFor(closed.workspace), name: 'eu4_research', arguments: {} }),
    /closed admission/)

  for (const [name, hide] of [['eu4_unknown', () => {}],
    ['eu4_research', h => h.mounted.delete('eu4_research')]]) {
    const { h, agent, admit } = await enteredSession(t, { goal: { id: 'goal-2', revision: 1, phase: 'active' } })
    hide(h)
    assert.match(sessionGuard(h)({ agent, name, arguments: {} }), /unavailable/)
    assert.equal(h.blocked().length, 1)
    assert.equal(h.blocked()[0].reason.code, 'operational-error')
    assert.equal((await admit(2)).kind, 'reject')
  }

  assert.throws(() => sessionHarness(t, { agentPresets: null }), /requires the agentPresets service/)
  const presetSession = sessionHarness(t)
  const admitStep = presetSession.handlers.get('agent/pre-step')
  for (const agent of [
    agentFor(presetSession.workspace, () => {}, 'ptc', [], 'ptc'),
    agentFor(presetSession.workspace, () => {}, 'minimal', [], 'minimal'),
    agentFor(presetSession.workspace, () => {}, 'unset', [], null),
    { ...agentFor(presetSession.workspace, () => {}, 'mismatch', [], 'standard'),
      session: { id: 'mismatch', header: { cwd: presetSession.workspace, agentPreset: 'ptc' }, snapshotEvents: () => [] } },
  ]) assert.equal((await admitStep({ agent, turn: 1 }, async () => ({ kind: 'enter' }))).kind, 'reject')
  assert.deepEqual(presetSession.launch(), presetSession.launchFacts)
  const drifted = await enteredSession(t)
  drifted.agent.ctx.preset = 'ptc'
  assert.equal((await drifted.admit(2)).kind, 'reject')
  assert.match(sessionGuard(drifted.h)({ agent: drifted.agent, name: 'read', arguments: {} }),
    /standard agent preset/)
})

const workerHandle = (done, value) => ({ done,
  collected: { stdout: stream(typeof value === 'string' ? value : JSON.stringify(value)),
    stderr: stream('') },
  waitForExit: () => Promise.resolve(true) })
const failedExit = { exitCode: 1, signal: null }
const settledWorker = (value, outcome = failedExit) => () => workerHandle(Promise.resolve(outcome), value)

test('live acquisition settlement is joined before checkpointing', { timeout: 15_000 }, async t => {
  const delayed = value => {
    const gate = deferred()
    return { finish: gate.resolve, worker: () => workerHandle(gate.promise, value) }
  }
  const capture = (h, flow, signal) => h.mounted.get('eu4_capture').execute(
    { request: 'prepared' }, { agent: flow.agent, signal: signal ?? new AbortController().signal })
  const opened = async options => {
    const { h, flow } = await enteredSession(t, { live: { capture: captureFixture() },
      goal: { id: 'goal-1', revision: 1, phase: 'active' }, ...options })
    h.setInitiator(flow.agent)
    write(h.workspace, 'renderer/live.c', 'int live;')
    return { h, ...flow }
  }
  const settle = (flow, turn = 1) => (flow.end(turn),
    flow.h.handlers.get('session/flush')(flow.agent.session))

  for (const failure of [
    { ok: false, status: 'failed', operational: { ok: true, settled: true },
      scientific: { status: 'incomplete' } },
    { ok: false, status: 'failed', operational: { ok: false, settled: true,
      process_outcome: 'not_started' }, request_error: true,
      scientific: { status: 'unestablished', problems: ['pre-launch validation refused'] } },
    { ok: false, status: 'failed', operational: { ok: false, settled: true,
      problems: ['settings_missing: no settings.txt'] } },
    { ok: false, status: 'failed', operational: { ok: false, settled: true,
      execution_outcome: 'not_started', problems: ['display_mode_unavailable. Retry exhausted.'],
      display_preflight: [{ retry: 'started' }, { retry: 'exhausted' }] } },
  ]) {
    const settledFailure = await opened({ worker: settledWorker(failure) })
    const operational = failure.operational.ok === false && failure.request_error !== true
    if (operational) settledFailure.h.jobs.push({ id: 'job-op' })
    const pending = capture(settledFailure.h, settledFailure)
    if (operational) await assert.rejects(pending, failure.operational.display_preflight
      ? /display_mode_unavailable.*Retry exhausted.*Launch record: .*launch-.*\.json/ : /operational failure/)
    else assert.deepEqual((await pending).operational, failure.operational)
    await tick()
    assert.equal(settledFailure.h.blocked().length, operational ? 1 : 0)
    if (operational) {
      assert.equal(settledFailure.h.blocked()[0].reason.code, 'operational-error')
      assert.equal((await settledFailure.admit(2)).kind, 'reject')
    }
    await settle(settledFailure)
    if (operational) assert.equal(settledFailure.h.jobs[0].killed, true)
    assert.notEqual(git(settledFailure.h.workspace, 'rev-parse', 'HEAD'), settledFailure.h.head)
    assert.equal(git(settledFailure.h.workspace, 'rev-parse', 'HEAD^'), settledFailure.h.head)
    assert.equal(git(settledFailure.h.workspace, 'status', '--porcelain'), '')
    if (operational) {
      const launch = settledFailure.h.launch()
      assert.equal(launch.operational.checkpoint, settledFailure.h.head)
      assert.equal(launch.settled, git(settledFailure.h.workspace, 'rev-parse', 'HEAD'))
      assert.equal(launch.operational.session, 'fixture')
      assert.deepEqual(launch.operational.settlement, failure.operational)
      assert.match(launch.operational.message, /durable checkpoint at failure=/)
      assert.doesNotMatch(launch.operational.message, /execution frontier unchanged/)
    }
  }
  const guard = await opened({ worker: settledWorker({ ok: false, status: 'unsupported',
    operational: { ok: true, settled: true, problems: [] },
    notice: 'Display preflight recovered on its only retry (display_mode_unavailable).',
    scientific: { status: 'unsupported', problems: [], diagnostics: [] } }) })
  const guarded = await capture(guard.h, guard)
  assert.equal(guarded.scientific.status, 'unsupported')
  assert.match(guarded.notice, /recovered on its only retry/)
  assert.equal(guard.h.blocked().length, 0)
  await settle(guard)
  assert.equal((await guard.admit(2)).kind, 'enter')

  for (const [name, value, outcome] of [
    ['restoration failed', { ok: false, acquisition: '/research/dsh-capture-recovery',
      operational: { ok: false, settled: false } }],
    ['termination uncertain', { ok: false, operational: { ok: false, settled: false,
      problems: ['the original execution did not establish termination'] } }],
    ['missing settlement evidence', { ok: false, operational: { ok: false } }],
    ['empty result object', {}],
    ['contradictory request flag', { ok: false, request_error: true,
      operational: { ok: false, settled: false, process_outcome: 'not_started' } }],
    ['live exit 2 refusal', '', { exitCode: 2, signal: null }],
    ['interrupted without result', '', { exitCode: null, signal: 'SIGTERM' }],
  ]) {
    await t.test(name, async () => {
      const { h, agent, admit, end } = await opened({ worker: settledWorker(value, outcome) })
      const pending = capture(h, { agent })
      await assert.rejects(pending, /operational failure/)
      await tick(); await tick()
      assert.equal((await admit(2)).kind, 'reject')
      assert.equal(h.disarmed(), 1)
      assert.equal(h.blocked()[0].reason.code, 'operational-error')
      assert.match(h.blocked()[0].reason.message, /settings_missing|termination|settlement|produced no result|operational result|explicit settlement|pre-launch|malformed operational/)
      end(1)
      await assert.rejects(h.sessions.flush(agent.session),
        /live acquisition settlement|interrupted/)
      assert.equal(h.flushes(), 1)
      assert.equal(git(h.workspace, 'rev-parse', 'HEAD'), h.head)
      assert.ok(fs.existsSync(path.join(h.workspace, 'renderer/live.c')))
      const launch = h.launch()
      assert.equal(launch.disposition, 'operational-error')
      assert.equal(launch.operational.checkpoint, h.head)
      assert.equal(launch.operational.session, 'fixture')
      assert.match(launch.operational.message, /launch record=.*launch-.*\.json/)
      assert.match(launch.operational.message, /session=fixture; durable checkpoint at failure=/)
      assert.doesNotMatch(launch.operational.message, /execution frontier unchanged/)
      if (value.acquisition) assert.equal(launch.operational.acquisition, value.acquisition)
      assert.match(launch.operational.message, /session trace=.*sessions/)
    })
  }

  const abortCapture = async value => {
    const pendingWorker = delayed(value)
    const flow = await opened({ worker: pendingWorker.worker })
    const controller = new AbortController()
    const pending = capture(flow.h, flow, controller.signal)
    await tick()
    controller.abort()
    pendingWorker.finish({ exitCode: 1, signal: null })
    await assert.rejects(pending)
    await tick()
    return flow
  }
  const cancelled = await abortCapture({ ok: false, operational: { ok: false, settled: true } })
  assert.equal(await cancelled.h.api.open(), true)
  await settle(cancelled)
  assert.notEqual(git(cancelled.h.workspace, 'rev-parse', 'HEAD'), cancelled.h.head)
  assert.equal(cancelled.h.launch().settled, git(cancelled.h.workspace, 'rev-parse', 'HEAD'))

  const bad = await abortCapture({ operational: { settled: true } })
  bad.end(1)
  await assert.rejects(bad.h.sessions.flush(bad.agent.session),
    /live acquisition settlement|interrupted/)
  assert.equal(git(bad.h.workspace, 'rev-parse', 'HEAD'), bad.h.head)
})

test('one changed round settles, checkpoints, admits and exposes the settled target', async t => {
  const { h, agent, admit, end } = await enteredSession(t)
  assert.equal(await h.api.qualificationTarget(), h.head)
  assert.equal((await h.handlers.get('agent/pre-step')({
    agent: agentFor(h.workspace), turn: 1 }, async () => ({ kind: 'enter' }))).kind, 'reject')
  const baseline = git(h.workspace, 'rev-parse', 'HEAD')
  h.runtime.spawn({})
  h.jobs.push({ id: 'active' })
  const roundSignal = h.api.signal()
  write(h.workspace, 'renderer/probe.c', 'int probe;')
  write(h.workspace, 'tools/shader_translate.py', '# translator\n')
  git(h.workspace, 'rm', '.gitignore'); git(h.workspace, 'mv', 'tools/rename.py', 'tools/renamed.py')
  await assert.rejects(h.api.qualificationTarget(), /clean candidate worktree/)
  end(1)
  const flushing = Promise.all([flushSession(h, agent), flushSession(h, agent)])
  const nextRound = admit(2)
  assert.equal(await Promise.race([nextRound.then(() => 'entered'), tick().then(() => 'pending')]), 'pending')
  assert.equal(roundSignal.aborted, true)
  assert.equal(git(h.workspace, 'rev-parse', 'HEAD'), baseline)
  h.finishWriters()
  await flushing
  assert.equal((await nextRound).kind, 'enter')
  assert.equal(git(h.workspace, 'rev-parse', 'HEAD^'), baseline)
  assert.deepEqual(git(h.workspace, 'show', '--no-renames', '--pretty=format:', '--name-only', 'HEAD').split('\n').sort(),
    ['.gitignore', 'renderer/probe.c', 'tools/rename.py', 'tools/renamed.py', 'tools/shader_translate.py'])
  assert.equal(h.spawned[0].called, 1)
  assert.equal(h.jobs[0].killed, true)
  assert.ok(h.jobs[0].finishedAt)
  const checkpointed = git(h.workspace, 'rev-parse', 'HEAD')
  assert.equal(await h.api.qualificationTarget(), checkpointed)
  assert.equal(h.launch().settled, checkpointed)
  write(h.workspace, 'renderer/probe.c', 'int changed;')
  git(h.workspace, 'add', 'renderer/probe.c')
  write(h.workspace, 'renderer/probe.c', 'int probe;')
  end(2)
  await h.handlers.get('session/flush')(agent.session)
  assert.equal(git(h.workspace, 'rev-parse', 'HEAD'), checkpointed)
  assert.equal(git(h.workspace, 'status', '--porcelain'), '')
  assert.equal(h.launch().settled, checkpointed)
  assert.equal((await admit(3)).kind, 'enter')
  write(h.workspace, 'renderer/probe.c', 'int moved; // staged'); git(h.workspace, 'add', 'renderer/probe.c')
  write(h.workspace, 'renderer/probe.c', 'int probe;'); end(3)
  const alternate = git(h.workspace, '-c', 'user.name=T', '-c', 'user.email=t@t', 'commit-tree', `${checkpointed}^{tree}`, '-p', checkpointed, '-m', 'alternate')
  const attrs = path.join(h.root, 'race.attributes'); fs.writeFileSync(attrs, 'renderer/probe.c filter=race\n')
  git(h.workspace, 'config', 'core.attributesFile', attrs)
  git(h.workspace, 'config', 'filter.race.clean', `ls ${h.gitDir}/.eu4-checkpoint-*.index >/dev/null 2>&1 && (/usr/bin/git update-ref refs/heads/candidate ${alternate} ${checkpointed} || true); /bin/cat`)
  await assert.rejects(h.handlers.get('session/flush')(agent.session), /branch-history change/)
  assert.deepEqual([(await admit(4)).kind, h.launch().settled], ['reject', checkpointed])
})

test('checkpoint admission refuses dangling links, gitlinks and moved history', async t => {
  const repo = repository(t)
  fs.mkdirSync(path.join(repo.workspace, 'renderer')); fs.symlinkSync('/missing-target', path.join(repo.workspace, 'renderer', 'link'))
  await assert.rejects(checkpoint(repo.config, 'probe', repo.head), /symlink/)
  fs.rmSync(path.join(repo.workspace, 'renderer', 'link'))
  fs.writeFileSync(path.join(repo.gitDir, 'index.lock'), 'foreign')
  await assert.rejects(checkpoint(repo.config, 'probe', repo.head), /active Git operation: index\.lock/)
  assert.equal(fs.readFileSync(path.join(repo.gitDir, 'index.lock'), 'utf8'), 'foreign'); fs.rmSync(path.join(repo.gitDir, 'index.lock'))
  for (const instruction of ['AGENTS.md', 'AGENTS.migration.md']) {
    write(repo.workspace, 'renderer/new.c', 'new')
    write(repo.workspace, instruction, 'changed\n')
    git(repo.workspace, 'add', 'renderer/new.c', instruction)
    await assert.rejects(checkpoint(repo.config, 'probe', repo.head), /outside the admitted scope/)
    assert.equal(git(repo.workspace, 'rev-parse', 'HEAD'), repo.head)
    git(repo.workspace, 'reset', '-q'); git(repo.workspace, 'checkout', '--', instruction)
    fs.rmSync(path.join(repo.workspace, 'renderer/new.c'))
  }
  const nested = path.join(repo.workspace, 'renderer', 'sub')
  fs.mkdirSync(nested); git(nested, 'init', '-q')
  write(nested, 'file', 'nested')
  git(nested, 'add', '.'); git(nested, '-c', 'user.name=T', '-c', 'user.email=t@t', 'commit', '-qm', 'nested')
  await assert.rejects(checkpoint(repo.config, 'probe', repo.head), /staged symlink or gitlink/)
  assert.equal(git(repo.workspace, 'rev-parse', 'HEAD'), repo.head)
  git(repo.workspace, 'reset', '-q'); write(nested, 'untracked', 'dirty')
  await assert.rejects(checkpoint(repo.config, 'probe', repo.head), /remaining unstaged or untracked changes/)
  assert.equal(git(repo.workspace, 'rev-parse', 'HEAD'), repo.head)
  fs.rmSync(nested, { recursive: true, force: true })
  git(repo.workspace, '-c', 'user.name=T', '-c', 'user.email=t@t', 'commit', '--allow-empty', '-qm', 'unexpected')
  await assert.rejects(checkpoint(repo.config, 'probe', repo.head), /branch-history change/)

  const { h, agent, admit, end } = await enteredSession(t)
  end(1)
  await h.handlers.get('session/flush')(agent.session)
  const baseline = git(h.workspace, 'rev-parse', 'HEAD')
  assert.equal((await admit(2)).kind, 'enter')

  write(h.workspace, 'tools/probe.py', 'TOOL = 1\n')
  write(h.workspace, 'validation/probe.py', 'CHECK = 1\n')
  write(h.workspace, 'tests/probe.py', 'TEST = 1\n')
  write(h.workspace, 'dsh/plugin/probe.js', 'export const probe = 1\n')
  write(h.workspace, 'docs/proposal.md', '# proposal\n')
  write(h.workspace, 'docs/credentials-policy.md', '# policy\n')
  write(h.workspace, 'tools/build/feature.py', 'FEATURE = 1\n')
  write(h.workspace, '.build/diagnostics/result.bin', 'disposable')
  write(h.workspace, '.build/experiments/log.txt', 'disposable')
  for (const [tool, rel] of [['write', 'docs/agents.md'], ['edit', 'tools/claude.local.md'],
    ['write', 'AGENTS.migration.md'], ['edit', 'docs/AGENTS.migration.md'],
    ['write', 'renderer/sub/agents.migration.md']]) {
    assert.match(sessionGuard(h)({ agent, name: tool,
      arguments: { file_path: path.join(h.workspace, rel) } }), /ordinary documentation/)
  }
  assert.equal(sessionGuard(h)({ agent, name: 'write',
    arguments: { file_path: path.join(h.workspace, 'docs/proposal.md') } }), undefined)
  end(2)
  await h.handlers.get('session/flush')(agent.session)
  const committed = git(h.workspace, 'show', '--pretty=format:', '--name-only', 'HEAD')
    .split('\n').filter(Boolean).sort()
  assert.deepEqual(committed, ['docs/credentials-policy.md', 'docs/proposal.md',
    'dsh/plugin/probe.js', 'tests/probe.py', 'tools/build/feature.py',
    'tools/probe.py', 'validation/probe.py'])
  assert.equal(fs.readFileSync(path.join(h.workspace, 'AGENTS.md'), 'utf8'),
    'active instructions\n')
  assert.equal(git(h.workspace, 'rev-parse', 'HEAD') !== baseline, true)
  assert.ok(fs.existsSync(path.join(h.workspace, '.build/diagnostics/result.bin')))

  for (const nestedInstruction of ['docs/agents.md', 'docs/AGENTS.migration.md',
    'renderer/sub/agents.migration.md']) {
    const { h: guarded, agent: gAgent, admit: gAdmit, end: gEnd } = await enteredSession(t)
    const before = git(guarded.workspace, 'rev-parse', 'HEAD')
    write(guarded.workspace, nestedInstruction, 'proposed policy\n')
    gEnd(1)
    await assert.rejects(flushSession(guarded, gAgent), /outside the admitted scope/)
    assert.equal(git(guarded.workspace, 'rev-parse', 'HEAD'), before)
    assert.equal((await gAdmit(2)).kind, 'reject')
  }

  for (const [staged, content, rejection, options] of [
    ['dsh/plugin/node_modules/pkg/index.js', 'generated\n', /outside the admitted scope/],
    ['tools/é.log', 'generated\n', /generated or ignored/],
    ['tools/compiled', Buffer.from([0, 1, 2, 0]), /staged binary artifact/],
    ['renderer/terminal.c', 'int terminal;', /native terminals remain active/,
      { terminals: [{ id: 'terminal' }] }],
    ['renderer/staged.c', 'first\n', /Command failed/, { lockRef: true, seconds: 1.5 }],
    ['renderer/staged.c', 'first\n', /active Git operation: index\.lock/, { indexLock: true }]]) {
    const { h: isolated, agent: isolatedAgent, admit: isolatedAdmit, end: isolatedEnd } =
      await enteredSession(t, { goal: { id: 'goal-1', revision: 1 }, ...options })
    const locked = options?.lockRef || options?.indexLock
    write(isolated.workspace, staged, locked ? 'first\n' : content)
    git(isolated.workspace, 'add', '-f', staged)
    if (locked) {
      write(isolated.workspace, staged, 'second\n')
      write(isolated.workspace, 'renderer/untracked.c', 'untracked\n')
    }
    if (options?.indexLock) fs.writeFileSync(path.join(isolated.gitDir, 'index.lock'), 'foreign')
    isolatedEnd(1)
    await assert.rejects(isolated.handlers.get('session/flush')(isolatedAgent.session), rejection)
    assert.equal(git(isolated.workspace, 'rev-parse', 'HEAD'), isolated.head)
    assert.ok(fs.existsSync(path.join(isolated.workspace, staged)))
    assert.equal((await isolatedAdmit(2)).kind, 'reject')
    assert.deepEqual([isolated.launch().disposition, isolated.disarmed()], ['checkpoint-failed', 1])
    isolated.setGoal({ id: 'goal-2', revision: 2 })
    changeGoal(isolated, isolatedAgent, 'edit', { id: 'goal-2', revision: 2 })
    assert.deepEqual(isolated.launch().goal, { id: 'goal-1', revision: 1 })
    if (locked) {
      assert.equal(git(isolated.workspace, 'show', `:${staged}`), 'first')
      assert.equal(fs.readFileSync(path.join(isolated.workspace, staged), 'utf8'), 'second\n')
      assert.equal(git(isolated.workspace, 'status', '--porcelain', '--', 'renderer/untracked.c'),
        '?? renderer/untracked.c')
      if (options.indexLock) assert.equal(fs.readFileSync(path.join(isolated.gitDir, 'index.lock'), 'utf8'), 'foreign')
      if (options.lockRef) await new Promise(resolve => setTimeout(resolve, 500))
      if (options.lockRef) assert.equal(isolated.launch().disposition, 'checkpoint-failed')
    }
  }
  const { h: lost, flow: lostFlow } = await enteredSession(t)
  fs.rmSync(lost.recordPath)
  lostFlow.end(1)
  await assert.rejects(lost.handlers.get('session/flush')(lostFlow.agent.session))
  assert.deepEqual([(await lostFlow.admit(2)).kind, lost.disarmed()], ['reject', 1])
})

test('settlement, deadline and operator cancellation close admission once', { timeout: 10_000 }, async t => {
  for (const trigger of ['settlement', 'deadline', 'pause', 'operator']) {
    const h = sessionHarness(t, trigger === 'settlement' ? { failSettlement: true }
      : trigger === 'deadline' ? { seconds: 0.3 }
      : { seconds: 30, ...(trigger === 'pause' ? { goal: { id: 'goal-1', revision: 1 } } : {}) })
    let workerAbortedAtCancel, disarmedAtCancel
    const cancelled = deferred()
    const { agent, admit, end } = flowFor(h, agentFor(h.workspace, () => {
      workerAbortedAtCancel = h.spawned[0].signal.aborted
      disarmedAtCancel = h.disarmed()
      h.cancel(); cancelled.resolve()
    }))
    assert.equal((await admit(1)).kind, 'enter')
    if (trigger === 'settlement') write(h.workspace, 'renderer/unstable.c', 'int unstable;')
    h.runtime.spawn({})
    h.jobs.push({ id: 'active' })
    assert.equal(h.api.open(), true)
    if (trigger === 'deadline') await cancelled.promise
    else if (trigger === 'pause') {
      h.setGoal({ id: 'goal-1', revision: 2, phase: 'paused' })
      changeGoal(h, agent, 'pause', { id: 'goal-1', revision: 2 })
    } else end(1, trigger === 'operator' ? { kind: 'aborted', reason: { kind: 'user' } } : undefined)
    const flushing = trigger === 'settlement'
      ? h.handlers.get('session/flush')(agent.session) : undefined
    h.finishWriters()
    if (trigger === 'settlement') await assert.rejects(flushing, /did not confirm shutdown/)
    else await tick()
    assert.equal(h.spawned[0].signal.aborted, true)
    assert.equal(h.jobs[0].killed, true)
    assert.equal(h.disarmed(), 1)
    assert.equal(h.cancelled(), trigger === 'deadline' || trigger === 'pause' ? 1 : 0)
    if (trigger === 'deadline' || trigger === 'pause')
      assert.deepEqual([workerAbortedAtCancel, disarmedAtCancel], [true, 1])
    assert.equal(h.api.open(), false)
    assert.equal(h.launch().disposition, trigger === 'settlement' ? 'settlement-failed'
      : trigger === 'deadline' ? 'expired' : trigger === 'pause' ? 'paused' : 'cancelled')
    if (trigger === 'settlement') assert.equal(git(h.workspace, 'rev-parse', 'HEAD'), h.head)
    assert.equal((await admit(2)).kind, 'reject')
    assert.match(sessionGuard(h)({ agent, name: 'eu4_qualify', arguments: {} }), /closed admission/)
  }

  const h = sessionHarness(t, { seconds: 0.3, goal: { id: 'goal-1', revision: 1 } })
  const outsider = agentFor(h.workspace, h.cancel, 'outsider')
  const second = sessionHarness(t, { repo: h.repo, stopPath: path.join(h.root, 'stopped-second') })
  changeGoal(h, outsider, 'create', { id: 'goal-x', revision: 1 })
  changeGoal(h, outsider, 'pause', { id: 'goal-x', revision: 2 })
  h.handlers.get('session/event')(outsider.session, { type: 'turn/end',
    data: { turn: 1, reason: { kind: 'aborted', reason: { kind: 'user' } } } })
  assert.deepEqual(h.launch(), h.launchFacts)
  const admit = h.handlers.get('agent/pre-step')
  const stale = agentFor(h.workspace, h.cancel, 'stale', [{ type: 'user/message' }])
  assert.equal((await admit({ agent: stale, turn: 1 }, async () => ({ kind: 'enter' }))).kind, 'reject')
  const wrong = agentFor(path.join(h.root, 'wrong'), h.cancel, 'wrong')
  assert.equal((await admit({ agent: wrong, turn: 1 }, async () => ({ kind: 'enter' }))).kind, 'reject')
  assert.deepEqual(h.launch(), h.launchFacts)
  const rejected = agentFor(h.workspace, h.cancel, 'rejected')
  assert.equal((await admit({ agent: rejected, turn: 1 }, async () => ({ kind: 'reject' }))).kind, 'reject')
  assert.deepEqual(h.launch(), h.launchFacts)
  const entered = deferred()
  const agent = agentFor(h.workspace, h.cancel, 'owner',
    [{ type: 'goal/change' }, { type: 'turn/start' }])
  const pending = admit({ agent, turn: 1 }, async () => { await entered.promise; return { kind: 'enter' } })
  await tick()
  assert.equal((await admit({ agent: agentFor(h.workspace, h.cancel, 'second'), turn: 1 },
    async () => ({ kind: 'enter' }))).kind, 'reject')
  entered.resolve()
  assert.equal((await pending).kind, 'enter')
  assert.deepEqual(h.launch(), { ...h.launchFacts, session: 'owner', disposition: 'open',
    goal: { id: 'goal-1', revision: 1 } })
  assert.deepEqual(second.launch(), second.launchFacts)
  changeGoal(h, outsider, 'edit', { id: 'goal-x', revision: 2 })
  assert.deepEqual(h.launch().goal, { id: 'goal-1', revision: 1 })
  h.setGoal({ id: 'goal-2', revision: 2 })
  changeGoal(h, agent, 'edit', { id: 'goal-2', revision: 2 })
  h.setGoal(undefined)
  changeGoal(h, agent, 'clear', { id: 'goal-1', revision: 2 })
  assert.deepEqual(h.launch().goal, { id: 'goal-2', revision: 2 })
  const expired = sessionHarness(t, { seconds: 0.05 })
  await new Promise(resolve => setTimeout(resolve, 100))
  assert.deepEqual(expired.launch(), { ...expired.launchFacts, disposition: 'expired' })
  await new Promise(resolve => setTimeout(resolve, 350))
  assert.equal(h.launch().disposition, 'expired')
  h.setGoal({ id: 'goal-resumed', revision: 1 })
  changeGoal(h, agent, 'resume', { id: 'goal-resumed', revision: 1 })
  assert.equal(h.launch().disposition, 'expired')
  assert.deepEqual(h.launch().goal, { id: 'goal-2', revision: 2 })
  for (const operation of ['edit', 'pause']) {
    const { h: lost, flow } = await enteredSession(t)
    fs.rmSync(lost.recordPath)
    lost.setGoal({ id: 'goal-2', revision: 2 })
    lost.handlers.get('goal/changed')({ agent: flow.agent, change: { operation } })
    assert.equal((await flow.admit(2)).kind, 'reject')
    assert.deepEqual([lost.disarmed(), lost.cancelled()], [1, operation === 'pause' ? 1 : 0])
  }
  const lost = sessionHarness(t), { admit: lostAdmit } = flowFor(lost)
  fs.rmSync(lost.recordPath)
  for (const turn of [1, 2]) assert.equal((await lostAdmit(turn)).kind, 'reject')
  assert.equal(lost.disarmed(), 1)
})

test('terminal goal changes close admission and admit only the native text wrap-up', { timeout: 10_000 }, async t => {
  for (const [operation, disposition] of [['complete', 'completed'], ['block', 'blocked']]) {
    const { h, agent, admit, end } = await enteredSession(t, { goal: { id: 'goal-1', revision: 1 } })
    settleGoal(h, agent, operation)
    assert.equal(h.launch().disposition, disposition)
    assert.deepEqual([h.disarmed(), h.cancelled()], [1, 0])
    assert.match(sessionGuard(h)({ agent, name: 'eu4_capture', arguments: {} }), /closed admission/)
    const step = (turn, messages) => h.handlers.get('agent/pre-step')({ agent, turn, messages },
      async () => ({ kind: 'enter' }))
    assert.equal((await step(1, [])).kind, 'reject')
    assert.equal((await step(1, [{ role: 'user', source: { kind: 'user' } }])).kind, 'reject')
    assert.equal((await step(1, [wrapupMessage(operation === 'complete' ? 'goal_complete' : 'goal_blocked')])).kind, 'enter')
    assert.equal((await step(2, [])).kind, 'reject')
    write(h.workspace, 'renderer/terminal.c', `int ${operation};`); end(1)
    const flushing = Promise.all([flushSession(h, agent), flushSession(h, agent)])
    h.finishWriters()
    await flushing
    assert.equal(git(h.workspace, 'rev-parse', 'HEAD^'), h.head)
    const settled = git(h.workspace, 'rev-parse', 'HEAD')
    assert.deepEqual([h.launch().settled, h.launch().disposition], [settled, disposition])
  }
})

test('idle external pause and clear close once without another turn end', { timeout: 10_000 }, async t => {
  for (const [operation, disposition] of [['pause', 'paused'], ['clear', 'cleared']]) {
    const { h, agent, admit, end } = await enteredSession(t, { goal: { id: 'goal-1', revision: 1 } })
    write(h.workspace, 'renderer/idle.c', 'int idle;')
    end(1)
    await h.handlers.get('session/flush')(agent.session)
    const head = git(h.workspace, 'rev-parse', 'HEAD')
    h.setInitiator(undefined)
    h.setGoal(operation === 'pause' ? { id: 'goal-1', revision: 2, phase: 'paused' } : undefined)
    changeGoal(h, agent, operation, { id: 'goal-1', revision: 2 })
    assert.equal(h.launch().disposition, disposition)
    assert.ok(fs.existsSync(h.stopPath))
    assert.deepEqual([h.disarmed(), h.cancelled()], [1, 1])
    assert.equal((await admit(2)).kind, 'reject')
    h.setGoal({ id: 'goal-2', revision: 1 })
    changeGoal(h, agent, 'create', { id: 'goal-2', revision: 1 })
    changeGoal(h, agent, 'resume', { id: 'goal-2', revision: 1 })
    assert.equal(await h.api.open(), false)
    assert.equal(h.launch().disposition, disposition)
    assert.equal(git(h.workspace, 'rev-parse', 'HEAD'), head)
  }
})

test('closure during a pending flush joins settlement and expiry cancels a wrap-up', { timeout: 10_000 }, async t => {
  const { h, agent, admit, end } = await enteredSession(t, { goal: { id: 'goal-1', revision: 1 } })
  h.runtime.spawn({})
  write(h.workspace, 'renderer/pending.c', 'int pending;')
  end(1)
  const first = h.handlers.get('session/flush')(agent.session)
  await tick()
  settleGoal(h, agent, 'complete')
  const second = h.handlers.get('session/flush')(agent.session)
  h.finishWriters()
  await Promise.all([first, second])
  assert.equal(git(h.workspace, 'rev-parse', 'HEAD^'), h.head)
  const settled = git(h.workspace, 'rev-parse', 'HEAD')
  assert.deepEqual([h.launch().settled, h.launch().disposition], [settled, 'completed'])

  const { h: late, flow } = await enteredSession(t, { seconds: 0.12, goal: { id: 'goal-1', revision: 1 } })
  settleGoal(late, flow.agent, 'complete')
  const wrapup = { agent: flow.agent, turn: 1, messages: [wrapupMessage('goal_complete')] }
  assert.equal((await late.handlers.get('agent/pre-step')(wrapup, async () => ({ kind: 'enter' }))).kind, 'enter')
  await new Promise(resolve => setTimeout(resolve, 300))
  assert.equal(late.cancelled(), 1)
  assert.equal(late.launch().disposition, 'completed')
  assert.equal((await late.handlers.get('agent/pre-step')(wrapup, async () => ({ kind: 'enter' }))).kind, 'reject')

  const { h: fail, flow: failure } = await enteredSession(t, { goal: { id: 'goal-1', revision: 1 } })
  fail.runtime.spawn({})
  write(fail.workspace, 'renderer/pending.c', 'int pending;'); failure.end(1)
  const pending = fail.handlers.get('session/flush')(failure.agent.session).catch(() => {})
  await tick(); fs.rmSync(fail.recordPath); fail.setGoal({ id: 'goal-2', revision: 2 })
  changeGoal(fail, failure.agent, 'edit', { id: 'goal-2', revision: 2 })
  let state = 'pending'
  const joined = fail.handlers.get('session/flush')(failure.agent.session).then(
    () => { state = 'resolved' }, () => { state = 'rejected' })
  await tick(); assert.equal(state, 'pending'); fail.finishWriters()
  await pending; await joined; assert.equal(state, 'rejected')
})

test('native persistence failure closes admission and preserves an earlier terminal event', async t => {
  const { h, agent, admit, end } = await enteredSession(t, { goal: { id: 'goal-1', revision: 1 } })
  settleGoal(h, agent, 'complete')
  assert.equal(h.launch().disposition, 'completed')
  h.setNativeFlushFailure(new Error('native storage failed'))
  end(1)
  await h.handlers.get('agent/status')({ agent, status: 'idle' })
  assert.ok(fs.existsSync(h.stopPath))
  assert.equal(h.launch().disposition, 'completed')
  assert.deepEqual([h.disarmed(), h.cancelled()], [1, 1])
  assert.equal(await h.api.open(), false)
  await assert.rejects(h.api.qualificationTarget(), /native storage failed/)
  h.setNativeFlushFailure(null)
  assert.equal((await admit(2)).kind, 'reject')

  for (const failure of [true, false])
    for (const external of [false, true]) {
      const { h: fresh, flow: freshFlow } = await enteredSession(t, { goal: { id: 'goal-1', revision: 1 } })
      if (failure) fresh.setNativeFlushFailure(new Error('native storage failed'))
      freshFlow.end(1)
      const gate = deferred()
      fresh.setNativeFlushGate(gate.promise)
      const initiated = external
        ? fresh.sessions.flush(freshFlow.agent.session).catch(() => {})
        : fresh.handlers.get('agent/status')({ agent: freshFlow.agent, status: 'idle' })
      await fresh.pluginFlush()
      const next = fresh.handlers.get('agent/pre-step')({ agent: freshFlow.agent, turn: 2 },
        async () => ({ kind: 'enter' }))
      const state = await Promise.race([
        next.then(result => result.kind, () => 'rejected'),
        tick().then(() => 'pending')])
      assert.equal(state, 'pending')
      gate.resolve()
      await initiated
      assert.equal((await next).kind, failure ? 'reject' : 'enter')
      if (failure) {
        assert.equal(fresh.launch().disposition, 'persistence-failed')
        assert.ok(fs.existsSync(fresh.stopPath))
        assert.equal(fresh.disarmed(), 1)
      }
    }

  const unrelated = sessionHarness(t)
  const unrelatedFlow = flowFor(unrelated)
  const unrelatedSession = { id: 'unrelated', header: { cwd: unrelated.workspace } }
  unrelated.setNativeFlushFailure(new Error('unrelated storage failed'))
  await assert.rejects(unrelated.sessions.flush(unrelatedSession), /unrelated storage failed/)
  unrelated.setNativeFlushFailure(null)
  assert.equal((await unrelatedFlow.admit(1)).kind, 'enter')
  unrelated.setNativeFlushFailure(new Error('unrelated storage failed'))
  await assert.rejects(unrelated.sessions.flush(unrelatedSession), /unrelated storage failed/)
  unrelated.setNativeFlushFailure(null)
  assert.equal(await unrelated.api.open(), true)

  const claiming = sessionHarness(t, { goal: { id: 'goal-1', revision: 1 } })
  const claimFlow = flowFor(claiming)
  const nextGate = deferred(), entered = deferred()
  const claimRun = claimFlow.admit(1, async () => {
    entered.resolve()
    await nextGate.promise
    return { kind: 'enter' }
  })
  await entered.promise
  claiming.setNativeFlushFailure(new Error('claimant storage failed'))
  await assert.rejects(claiming.sessions.flush(claimFlow.agent.session), /claimant storage failed/)
  assert.equal(claiming.launch().disposition, 'persistence-failed')
  assert.ok(fs.existsSync(claiming.stopPath))
  assert.equal(claiming.disarmed(), 1)
  nextGate.resolve()
  assert.equal((await claimRun).kind, 'reject')

  const downstream = sessionHarness(t, { goal: { id: 'goal-1', revision: 1 } })
  const downstreamFlow = flowFor(downstream)
  const flushGate = deferred(), downstreamStarted = deferred()
  downstream.setNativeFlushGate(flushGate.promise)
  const downstreamRun = downstreamFlow.admit(1, async () => {
    const flushing = downstream.sessions.flush(downstreamFlow.agent.session)
    flushing.catch(() => {})
    downstreamStarted.resolve()
    return { kind: 'enter' }
  })
  await downstreamStarted.promise
  assert.equal(await Promise.race([
    downstreamRun.then(result => result.kind),
    tick().then(() => 'pending')]), 'pending')
  flushGate.resolve()
  assert.equal((await downstreamRun).kind, 'enter')

  const { h: external, flow: externalFlow } = await enteredSession(t)
  write(external.workspace, 'renderer/recovered.c', 'int recovered;')
  external.setNativeFlushFailure(new Error('native storage offline'))
  await assert.rejects(external.sessions.flush(externalFlow.agent.session), /native storage offline/)
  assert.equal(await external.api.open(), false)
  external.setNativeFlushFailure(null)
  externalFlow.end(1)
  await Promise.all([external.sessions.flush(externalFlow.agent.session),
    external.sessions.flush(externalFlow.agent.session)])
  const settled = git(external.workspace, 'rev-parse', 'HEAD')
  assert.equal(git(external.workspace, 'rev-parse', 'HEAD^'), external.head)
  assert.notEqual(settled, external.head)
  assert.deepEqual([git(external.workspace, 'status', '--porcelain'),
    fs.readFileSync(path.join(external.workspace, 'renderer/recovered.c'), 'utf8')],
  ['', 'int recovered;'])
  assert.deepEqual([external.launch().settled, external.launch().disposition], [settled, 'persistence-failed'])
  assert.equal((await externalFlow.admit(2)).kind, 'reject')
})

test('malformed prepared references remain correctable live requests', { timeout: 10_000 }, async t => {
  const results = [
    { ok: false, status: 'failed', acquisition: null, request_error: true,
      operational: { ok: false, settled: true, execution_outcome: 'not_started',
        problems: ['the prepared association reference is malformed'] },
      scientific: { status: 'unestablished', problems: [] } },
    { ok: true, status: 'observed', acquisition: '/evidence/research/dsh-trace-ok',
      operational: { ok: true, settled: true, problems: [] },
      scientific: { status: 'observed', problems: [] } },
  ]
  const worker = () => workerHandle(Promise.resolve(failedExit), results.shift())

  const { h, agent } = await enteredSession(t, {
    live: { capture: captureFixture(undefined, binding('/candidate/.build/x86_64/libeu4-metal-live.dylib')) },
    goal: { id: 'goal-1', revision: 1, phase: 'active' }, worker })
  const trace = h.mounted.get('eu4_trace')
  const signal = () => new AbortController().signal
  const first = await trace.execute({
    function: '_GfxCreateDepthStencilState', rva: '0x15e9d61', mode: 'metal-live',
    replacement: 'eu4_metal_live_create_depth_stencil_state',
    prepared_association: 'evidence:../outside' }, { agent, signal: signal() })
  assert.equal(first.request_error, true)
  assert.deepEqual([h.blocked().length, h.disarmed(), h.api.open()], [0, 0, true])
  const second = await trace.execute({
    function: '_GfxCreateDepthStencilState', rva: '0x15e9d61', mode: 'gl' },
  { agent, signal: signal() })
  assert.equal(second.ok, true)
  assert.equal(h.launch().disposition, 'open')
  assert.deepEqual([h.blocked().length, h.disarmed()], [0, 0])
})

test('required identity prerequisites block the goal for trace and live compare', { timeout: 10_000 }, async t => {
  const prerequisite = 'required function-identity prerequisite: corpus unavailable'
  const traceFailure = { ok: false, status: 'unavailable', acquisition: '/evidence/research/dsh-trace-x',
    operational: { ok: false, settled: true, problems: [prerequisite] },
    scientific: { status: 'unavailable', problems: [] } }
  const compareFailure = { status: 'unavailable', detail: prerequisite,
    operational: { ok: false, problems: [prerequisite] } }
  const ordinary = { disposition: 'incomparable',
    findings: ['the acquisitions are not of the same function and entry'],
    identity: {}, source: {} }
  for (const response of [traceFailure, compareFailure, ordinary]) {
    const trace = response === traceFailure
    const { h, agent, admit } = await enteredSession(t, {
      live: trace ? { capture: captureFixture() } : undefined,
      goal: { id: 'goal-1', revision: 1, phase: 'active' }, worker: settledWorker(response) })
    if (!trace) for (const name of ['dsh-trace-aaaaaaaa', 'dsh-trace-bbbbbbbb'])
      fs.mkdirSync(path.join(h.root, 'evidence', 'research', name), { recursive: true })
    h.setInitiator(agent)
    const call = h.mounted.get(trace ? 'eu4_trace' : 'eu4_live_compare').execute(trace
      ? { function: '_GfxCreateDepthStencilState', rva: '0x15e9d61', mode: 'gl' }
      : { reference: 'evidence:dsh-trace-aaaaaaaa', candidate: 'evidence:dsh-trace-bbbbbbbb', out: 'out' },
    { agent, signal: new AbortController().signal })
    if (response === ordinary) {
      assert.equal((await call).disposition, 'incomparable')
      assert.deepEqual([h.blocked().length, h.disarmed()], [0, 0])
    } else {
      await assert.rejects(call, /operational failure/)
      await tick(); await tick()
      assert.deepEqual([h.blocked().length, h.blocked()[0].reason.code, h.disarmed()],
        [1, 'operational-error', 1])
      assert.equal((await admit(2)).kind, 'reject')
    }
  }
})

test('the reserve applies to new rounds before and after awaits, never active steps', async t => {
  const now = performance.now.bind(performance)
  let elapsed = 0
  t.mock.method(performance, 'now', () => now() + elapsed)
  for (const when of ['before', 'during', 'active']) {
    const { h, admit, end } = await enteredSession(t, { seconds: 720,
      goal: { id: 'goal-1', revision: 1, phase: 'active' } })
    write(h.workspace, 'renderer/last-work.c', 'int last_work;')
    h.runtime.spawn({})
    end(1)
    h.finishWriters()
    if (when === 'active') assert.equal((await admit(2)).kind, 'enter')
    if (when !== 'during') elapsed += 240_000
    const next = await admit(2, async () => {
      assert.notEqual(when, 'before')
      if (when === 'during') elapsed += 240_000
      return { kind: 'enter' }
    })
    if (when === 'active') {
      assert.equal(next.kind, 'enter')
      assert.equal(fs.existsSync(h.stopPath), false)
      assert.equal(h.disarmed(), 0)
      assert.equal(h.launch().disposition, 'open')
      end(2)
      continue
    }
    assert.equal(next.kind, 'reject')
    const settled = git(h.workspace, 'rev-parse', 'HEAD')
    assert.notEqual(settled, h.head)
    assert.equal(git(h.workspace, 'status', '--porcelain'), '')
    assert.equal(git(h.workspace, 'show', '--pretty=format:', '--name-only', 'HEAD'),
      'renderer/last-work.c')
    assert.equal(h.api.open(), false)
    assert.equal(h.disarmed(), 1)
    assert.ok(fs.existsSync(h.stopPath))
    const terminal = h.launch()
    assert.equal(terminal.disposition, 'expired')
    assert.equal(terminal.settled, settled)
    assert.equal((await admit(2)).kind, 'reject')
    assert.deepEqual(h.launch(), terminal)
  }
  // T1: two consecutive idle rounds near reserve (<13m) close cleanly; a tool call resets the counter.
  const { h: idle, flow: idleFlow } = await enteredSession(t, { seconds: 720,
    goal: { id: 'goal-1', revision: 1, phase: 'active' } })
  idleFlow.end(1)
  assert.equal((await idleFlow.admit(2)).kind, 'enter')
  assert.equal(sessionGuard(idle)({ agent: idleFlow.agent, name: 'bash', arguments: {} }), undefined)
  idleFlow.end(2)
  assert.equal((await idleFlow.admit(3)).kind, 'enter')
  idleFlow.end(3)
  assert.equal((await idleFlow.admit(4)).kind, 'enter')
  idleFlow.end(4)
  assert.equal((await idleFlow.admit(5)).kind, 'reject')
  assert.deepEqual([idle.launch().disposition, idle.disarmed()], ['expired', 1])
  idle.finishWriters()
})

test('expiry with failed settlement still attempts native persistence', async t => {
  const { h, agent, admit, end } = await enteredSession(t, { seconds: 0.05, failSettlement: true })
  write(h.workspace, 'renderer/expired.c', 'int expired;'); h.runtime.spawn({}); end(1)
  agent.status = 'idle'
  await new Promise(resolve => setTimeout(resolve, 120))
  h.finishWriters()
  await new Promise(resolve => setTimeout(resolve, 20))
  assert.equal(h.flushes(), 1)
  assert.equal(git(h.workspace, 'rev-parse', 'HEAD'), h.head)
  assert.equal(h.launch().disposition, 'expired')
  assert.ok(fs.existsSync(path.join(h.workspace, 'renderer/expired.c')))
  assert.equal((await admit(2)).kind, 'reject')
})

test('pinned DSH instruction loader renders only AGENTS.migration.md without truncation', async t => {
  const dshBin = fs.realpathSync(execFileSync('/usr/bin/which', ['dsh'], { encoding: 'utf8' }).trim())
  const loader = await import(pathToFileURL(path.resolve(path.dirname(dshBin),
    '../node_modules/@deepseek-ai/dsh-agent-instructions/lib/index.js')).href)
  const root = scratch(t), dshHome = path.join(root, 'dsh'), agentsHome = path.join(root, 'agents')
  const config = { dshHome, agentsHome, maxBytes: 65536,
    instructionFileCandidates: ['AGENTS.migration.md'], localInstructionFileCandidates: [] }
  const candidate = path.join(root, 'candidate')
  fs.mkdirSync(path.join(candidate, '.git'), { recursive: true })
  write(candidate, 'AGENTS.md', 'DEV_SENTINEL\n')
  write(candidate, 'AGENTS.local.md', 'LOCAL_DEV_SENTINEL\n')
  write(candidate, 'CLAUDE.md', 'CLAUDE_SENTINEL\n')
  write(candidate, 'CLAUDE.local.md', 'CLAUDE_LOCAL_SENTINEL\n')
  write(candidate, 'AGENTS.migration.md', 'MIGRATION_SENTINEL\n')
  assert.deepEqual((await loader.discoverBaselineInstructionFiles({ cwd: candidate, ...config }))
    .map(file => file.displayPath), ['AGENTS.migration.md'])
  const synthetic = await loader.loadBaselineInstructions({ cwd: candidate, ...config })
  assert.deepEqual([synthetic.omitted, synthetic.truncated], [[], []])
  assert.match(synthetic.text, /MIGRATION_SENTINEL/)
  for (const excluded of ['DEV_SENTINEL', 'LOCAL_DEV_SENTINEL', 'CLAUDE_SENTINEL', 'CLAUDE_LOCAL_SENTINEL'])
    assert.doesNotMatch(synthetic.text, new RegExp(excluded))

  const repoDiscovered = await loader.discoverBaselineInstructionFiles({ cwd: INFRA, ...config })
  assert.deepEqual(repoDiscovered.map(file => file.displayPath), ['AGENTS.migration.md'])
  const actual = await loader.loadBaselineInstructions({ cwd: INFRA, ...config })
  assert.deepEqual([actual.omitted, actual.truncated], [[], []])
  assert.ok(Buffer.byteLength(actual.text, 'utf8') <= 12 * 1024)
  assert.ok(actual.text.includes(fs.readFileSync(path.join(INFRA, 'AGENTS.migration.md'), 'utf8').trim()))
  assert.doesNotMatch(actual.text, /# EU4 workbench development|## 7\. Source budget/)
})

test('settlement reconciliation selects exact records, runs on transitions only, and fails operationally', async t => {
  let validA = true, failProof = false, proofPayload = null, proofCalls = 0, proofGate = null
  const settledA = () => ({ version: 2, questions: [], settlement: {
    id: 'q-a', question: 'Settle A', scope: resolveScope, stage: 'metal', effects: resolveQuestion.effects,
    results: [['r-og', 'gl/gl-live', ['o', 'g']], ['r-gm', 'gl-live/metal-live', ['g', 'm']],
      ['r-om', 'gl/metal-live', ['o', 'm']]].map(([id, pair, keys]) => ({
      id, question: 'q-a', pair, reviewed: true, disposition: 'exact', input_differences: {},
      effects: resolveQuestion.effects, keys, observations: [] })),
  } })
  const makeWorker = () => spec => {
    const idx = spec.argv.indexOf('--progress')
    if (idx < 0) return settledWorker({}, { exitCode: 0, signal: null })()
    proofCalls += 1
    if (failProof) return settledWorker({}, { exitCode: 1, signal: 'SIGKILL' })()
    if (proofPayload !== null) return settledWorker(proofPayload, { exitCode: 0, signal: null })()
    const plan = JSON.parse(spec.argv[idx + 1])
    const worker = settledWorker({ disposition: 'exact',
      applicable: plan.records.filter(r => r.question === 'q-a' && validA).map(r => r.id),
      rejected: validA ? {} : Object.fromEntries(plan.records.map(r => [r.id, 'comparator changed'])) },
    { exitCode: 0, signal: null })()
    return proofGate ? { ...worker,
      done: proofGate.promise.then(() => Promise.resolve({ exitCode: 0, signal: null })) } : worker
  }
  const start = (extra = {}) => {
    const h = sessionHarness(t, { integrationCommit: COMMIT, science: settledA(),
      live: { capture: captureFixture() }, worker: makeWorker(), ...extra })
    t.after(() => h.finishWriters())
    return { h, flow: flowFor(h) }
  }
  const guard = (s, name, args) => sessionGuard(s.h)({ agent: s.flow.agent, name, arguments: args })
  // 0) Offline session omits live tools, injects explicit offline-only notice, and refuses completion.
  const off = start({ live: undefined })
  assert.equal(off.h.mounted.has('eu4_trace'), false)
  assert.equal(off.h.mounted.has('eu4_capture'), false)
  assert.match((await off.flow.admit(1)).messages[0].content[0].text, /offline-only/)
  assert.match(guard(off, 'update_goal', { action: 'complete' }), /offline-only/)
  assert.equal(guard(off, 'update_goal', { action: 'block' }), undefined)
  assert.equal(guard(off, 'edit', { file_path: 'renderer/a.c' }), undefined)
  write(off.h.workspace, 'renderer/offline.c', 'int offline;')
  off.flow.end(1); await flushSession(off.h, off.flow.agent)
  assert.notEqual(off.h.launch().settled, off.h.head)
  const bareOffline = sessionHarness(t, { live: undefined })
  t.after(() => bareOffline.finishWriters())
  const bareFlow = flowFor(bareOffline)
  assert.equal((await bareFlow.admit(1)).kind, 'enter')
  assert.match(sessionGuard(bareOffline)({ agent: bareFlow.agent, name: 'update_goal',
    arguments: { action: 'complete' } }), /offline-only/)
  // 1) Startup with valid A checks once across steps; launch-time integration drift notice does not claim invalid_provenance.
  validA = true; failProof = false; proofCalls = 0
  const s1 = start({ validatorDrift: { commit: '173b0e75' + '0'.repeat(32), integration: ['renderer/metal/backend.h'], candidate: [] } })
  const exec = (name, args) => s1.h.mounted.get(name).execute(args, { agent: s1.flow.agent })
  const msg1 = (await s1.flow.admit(1)).messages[0].content[0].text
  assert.match(msg1, /earliest material gap.*refresh the approved validator/)
  assert.doesNotMatch(msg1, /eu4_qualify/)
  assert.equal((await s1.flow.admit(1)).messages?.length ?? 0, 0)
  assert.deepEqual([proofCalls, s1.h.launch().science.settlement.id], [1, 'q-a'])
  const s1Status = () => exec('eu4_progress', { action: 'status' })
  assert.equal((await s1Status()).settlement.applicable, true)
  // R04: mutating tool invalidates cached settlementKey -> goal completion refused before next pre-step,
  // while eu4_progress status reconciles cleanly without requiring an extra pre-step.
  assert.equal(guard(s1, 'edit', { file_path: 'renderer/a.c' }), undefined)
  assert.match(guard(s1, 'update_goal', { action: 'complete' }), /Reconcile/)
  const s1AfterEdit = (await s1Status()).settlement
  assert.deepEqual([s1AfterEdit.applicable, s1AfterEdit.applicable_reason, proofCalls], [true, undefined, 2])
  assert.equal((await s1.flow.admit(1)).kind, 'enter')
  assert.deepEqual([proofCalls, (await s1Status()).settlement.applicable], [2, true])
  // Same-step bash also triggers clean reconciliation on status with no duplicate proofCheck.
  assert.equal(guard(s1, 'bash', { command: 'date -u' }), undefined)
  assert.deepEqual([(await s1Status()).settlement.applicable, proofCalls], [true, 3])
  assert.deepEqual([(await s1Status()).settlement.applicable, proofCalls], [true, 3])
  for (const [payload, ok] of [[{ diagnostic: true, evidence_root: '/e', inspector_source: { head: COMMIT } }, true],
      [{ diagnostic: true, input: '/w', sha256: 'a', source: { head: COMMIT } }, true],
      [{ diagnostic: true, evidence_root: '/e' }, false]]) {
    const ic = sessionHarness(t, { worker: () => settledWorker(payload, { exitCode: 0, signal: null })() })
    t.after(() => ic.finishWriters())
    const iflow = flowFor(ic); assert.equal((await iflow.admit(1)).kind, 'enter')
    const p = ic.mounted.get('eu4_inspect').execute({}, { agent: iflow.agent })
    if (ok) assert.equal((await p).diagnostic, true); else await assert.rejects(p, /malformed|unrecognized|operational/)
  }
  // R05: invalid defer with no active question returns ordinary error without throwing internal reconciliation error.
  const badDef = await exec('eu4_progress', { action: 'defer', id: 'stale', reason: 'gap', dossier: 'docs/x.md' })
  assert.deepEqual([badDef.ok, badDef.detail], [false, 'Use the current investigation ID.'])
  // 2) Defer B when A stays valid keeps A settled (no proof check on A during defer).
  proofCalls = 0
  const b1 = await exec('eu4_progress', { ...resolveQuestion, scope: { ...resolveScope, entry: '0xabc' } })
  assert.equal(proofCalls, 0)
  const d1 = await exec('eu4_progress', { action: 'defer', id: b1.active.id, reason: 'gap', dossier: 'docs/x.md' })
  assert.deepEqual([d1.ok, d1.active, proofCalls, s1.h.launch().science.settlement.id], [true, null, 0, 'q-a'])
  // 3) Open B while A is valid; then A becomes invalid; defer B does NOT resurrect A into active.
  validA = true
  const b2 = await exec('eu4_progress', { ...resolveQuestion, scope: { ...resolveScope, entry: '0xdef' } })
  validA = false; proofCalls = 0
  const d2 = await exec('eu4_progress', { action: 'defer', id: b2.active.id, reason: 'gap', dossier: 'docs/x.md' })
  assert.deepEqual([d2.ok, d2.active, proofCalls, s1.h.launch().science.settlement.id],
    [true, null, 0, 'q-a'])
  // 4) Startup with invalid A records invalidated + rejection_reasons without resurrecting A; candidate drift notice names eu4_qualify rejection.
  validA = false; proofCalls = 0
  const s2 = start({ validatorDrift: { commit: '173b0e75' + '0'.repeat(32), integration: [], candidate: ['abi.h'] } })
  assert.match((await s2.flow.admit(1)).messages[0].content[0].text, /earliest material gap.*eu4_qualify will reject/)
  assert.equal(proofCalls, 1)
  assert.equal(s2.h.launch().science.questions.length, 0)
  assert.equal(s2.h.launch().science.settlement.id, 'q-a')
  assert.deepEqual(s2.h.launch().science.settlement.rejection_reasons, ['comparator changed'])
  assert.match(guard(s2, 'update_goal', { action: 'complete' }), /no longer applicable.*comparator changed/)
  const s2Exec = (name, args) => s2.h.mounted.get(name).execute(args, { agent: s2.flow.agent })
  const s2Status = await s2Exec('eu4_progress', { action: 'status' })
  assert.deepEqual([s2Status.active, s2Status.settlement.applicable, s2Status.settlement.rejection_reasons],
    [null, false, ['comparator changed']])
  assert.equal(guard(s2, 'edit', { file_path: 'renderer/a.c' }), undefined)
  const staleStatus = await s2Exec('eu4_progress', { action: 'status' })
  assert.deepEqual([staleStatus.settlement.applicable, staleStatus.settlement.applicable_reason,
    staleStatus.settlement.rejection_reasons], [false, undefined, ['comparator changed']])
  assert.equal((await s2Exec('eu4_progress', { ...resolveQuestion, scope: { ...resolveScope, entry: '0x123' } })).ok, true)
  // 5) R09: background job blocks cached reconciliation and goal completion until finished and re-verified.
  validA = true; proofCalls = 0
  const bg = start()
  assert.deepEqual([(await bg.flow.admit(1)).kind, proofCalls], ['enter', 1])
  const bgExec = (name, args) => bg.h.mounted.get(name).execute(args, { agent: bg.flow.agent })
  assert.equal((await bgExec('eu4_progress', { action: 'status' })).settlement.applicable, true)
  bg.h.jobs.push({ id: 'bg-1' })
  const bgRunning = (await bgExec('eu4_progress', { action: 'status' })).settlement
  assert.deepEqual([bgRunning.applicable, bgRunning.applicable_reason, proofCalls],
    [null, 'active_background_jobs', 1])
  assert.equal(guard(bg, 'bash', { command: 'true', run_in_background: true }), undefined)
  assert.deepEqual([(await bg.flow.admit(1)).kind, proofCalls], ['enter', 1])
  assert.equal((await bgExec('eu4_progress', { action: 'status' })).settlement.applicable, null)
  assert.match(guard(bg, 'update_goal', { action: 'complete' }), /background jobs/i)
  validA = false
  bg.h.jobs[0].finishedAt = Date.now()
  assert.match(guard(bg, 'update_goal', { action: 'complete' }), /Reconcile/)
  const bgDone = (await bgExec('eu4_progress', { action: 'status' })).settlement
  assert.deepEqual([bgDone.applicable, bgDone.rejection_reasons, proofCalls],
    [false, ['comparator changed'], 2])
  assert.equal((await bg.flow.admit(1)).kind, 'enter')
  assert.deepEqual([proofCalls, bg.h.launch().science.questions.length, bg.h.launch().science.settlement.rejection_reasons,
    (await bgExec('eu4_progress', { action: 'status' })).settlement.applicable],
  [2, 0, ['comparator changed'], false])
  assert.match(guard(bg, 'update_goal', { action: 'complete' }), /no longer applicable.*comparator changed/)
  // 5b) Mutating during a new investigation leaves the prior settlement's applicability unestablished.
  validA = true; proofCalls = 0
  const active = start()
  assert.deepEqual([(await active.flow.admit(1)).kind, proofCalls], ['enter', 1])
  const activeExec = (name, args) => active.h.mounted.get(name).execute(args, { agent: active.flow.agent })
  assert.equal((await activeExec('eu4_progress', { action: 'status' })).settlement.applicable, true)
  const openedAfter = await activeExec('eu4_progress', { ...resolveQuestion, scope: { ...resolveScope, entry: '0x321' } })
  assert.equal(openedAfter.ok, true)
  assert.equal(guard(active, 'edit', { file_path: 'renderer/a.c' }), undefined)
  const activeStatus = (await activeExec('eu4_progress', { action: 'status' })).settlement
  assert.deepEqual([activeStatus.applicable, activeStatus.applicable_reason, proofCalls],
    [null, 'active_investigation', 1])
  assert.equal((await active.flow.admit(1)).kind, 'enter')
  assert.equal(proofCalls, 1)
  assert.equal((await activeExec('eu4_progress', { action: 'status' })).settlement.applicable, null)
  assert.equal((await activeExec('eu4_progress', { action: 'defer', id: openedAfter.active.id,
    reason: 'gap', dossier: 'docs/x.md' })).ok, true)
  assert.equal((await active.flow.admit(1)).kind, 'enter')
  assert.deepEqual([proofCalls, (await activeExec('eu4_progress', { action: 'status' })).settlement.applicable], [2, true])
  // 6) R10: worker failure or incomplete/malformed proof responses fail operationally without invalidating A.
  for (const payload of [
    null,
    { disposition: 'exact' },
    { disposition: 'exact', applicable: ['r-og', 'r-gm'], rejected: {} },
    { disposition: 'exact', applicable: ['r-og', 'r-gm', 'r-om'], rejected: { 'r-om': 'dup' } },
    { disposition: 'exact', applicable: ['r-og', 'r-gm'], rejected: { 'r-om': '' } },
  ]) {
    failProof = payload === null; proofPayload = payload
    const bad = start()
    assert.deepEqual([(await bad.flow.admit(1)).kind, bad.h.launch().disposition,
      bad.h.launch().science.settlement.id], ['reject', 'operational-error', 'q-a'])
  }
  failProof = false; proofPayload = null
  // 7) Canceling status while settlement proof is pending neither publishes nor fails it.
  validA = true; proofCalls = 0
  const canceled = start()
  const canceledExec = (name, args, signal) =>
    canceled.h.mounted.get(name).execute(args, { agent: canceled.flow.agent, signal })
  assert.equal((await canceled.flow.admit(1)).kind, 'enter')
  assert.equal(guard(canceled, 'edit', { file_path: 'renderer/a.c' }), undefined)
  const gate = deferred()
  proofGate = gate
  const controller = new AbortController()
  const pendingStatus = canceledExec('eu4_progress', { action: 'status' }, controller.signal)
  await tick()
  controller.abort(new Error('status-canceled'))
  gate.resolve()
  await assert.rejects(pendingStatus, /status-canceled/)
  proofGate = null
  assert.equal(proofCalls, 2)
  assert.match(guard(canceled, 'update_goal', { action: 'complete' }), /Reconcile/)
  const recovered = await canceledExec('eu4_progress', { action: 'status' })
  assert.equal(recovered.settlement.applicable, true)
  assert.equal(proofCalls, 3)
})

test('eu4_progress status, og_only settlement, nested dependency obligations, and scope-matched Metal admission', async t => {
  const proof = () => true
  const withScope = (r, entry, caller, tag = '') => {
    for (const item of [r.identity.reference, r.identity.candidate]) {
      item.entry = entry; if (caller) item.caller = caller; item.acquisition += tag
    }
    return r
  }
  let writes = 0
  const science = scientificProgress(null, () => { writes += 1 })
  // 1) Read-only status: zero mutation, zero persistence; compact stress bound on large state.
  assert.deepEqual([science.progress({ action: 'status' }), writes],
    [{ ok: true, active: null, settlement: null, deferred_count: 0, deferred: [] }, 0])
  const realEffect = 'texture-update-header-and-arguments'
  const realDossier = 'docs/knowledge/gfx/textures/_GfxInitializeRenderTargetTexture.md'
  const stressEffects = [realEffect,
    ...Array.from({ length: 11 }, (_, i) => `stress-effect-${i}`)]
  const stressResults = Array.from({ length: 40 }, (_, i) => ({
    id: `r-${i}`, question: 'q-stress', pair: 'gl/gl-live', reviewed: true,
    disposition: 'exact', effects: stressEffects,
    findings: [`long diagnostic finding ${'x'.repeat(240)}`],
  }))
  const stressState = {
    version: 2,
    questions: [{ id: 'q-stress', question: 'Q '.repeat(250), scope: resolveScope,
      stage: 'og', effects: stressEffects,
      dependencies: Array.from({ length: 12 }, (_, i) => ({
        id: `dep-${i}`, effects: stressEffects, scope: resolveScope })),
      results: stressResults }],
    settlement: { id: 's-stress', question: 'S '.repeat(200), scope: resolveScope,
      stage: 'metal', effects: stressEffects, correspondence: 'ogm',
      dossier: realDossier,
      invalidated: Array.from({ length: 10 }, (_, i) => `invalidated ${i} ${'v'.repeat(80)}`),
      rejection_reasons: Array.from({ length: 10 }, (_, i) => `reason ${i} ${'w'.repeat(80)}`),
      results: stressResults.slice(0, 30) },
    deferred: Array.from({ length: 32 }, (_, i) => ({
      id: `def-${i}`, question: 'Deferred '.repeat(120), scope: resolveScope,
      effects: stressEffects, reason: 'Reason '.repeat(120), dossier: realDossier,
    })),
  }
  const stressBefore = JSON.stringify(stressState)
  const stressStatus = scientificProgress(stressState, () => {}).progress({ action: 'status' })
  assert.equal(JSON.stringify(stressState), stressBefore)
  assert.deepEqual([stressStatus.active.result_count, stressStatus.active.results.length,
    stressStatus.settlement.applicable, stressStatus.settlement.result_count,
    stressStatus.deferred_count, stressStatus.deferred.length], [40, 6, null, 30, 32, 5])
  assert.ok(Buffer.byteLength(JSON.stringify(stressStatus), 'utf8') < 6 * 1024)
  assert.deepEqual([stressStatus.active.id, stressStatus.active.dependencies[0].id,
    stressStatus.settlement.id, stressStatus.deferred[0].id],
  ['q-stress', 'dep-0', 's-stress', 'def-27'])
  assert.deepEqual([stressStatus.active.effects_omitted, stressStatus.active.dependencies_omitted,
    stressStatus.active.dependencies[0].effects_omitted, stressStatus.active.results[0].effects_omitted,
    stressStatus.active.results_omitted, stressStatus.settlement.effects_omitted,
    stressStatus.settlement.invalidated_omitted, stressStatus.settlement.rejection_reasons_omitted,
    stressStatus.deferred_omitted, stressStatus.deferred[0].effects_omitted],
  [8, 9, 10, 10, 34, 8, 6, 6, 27, 11])
  assert.deepEqual(stressStatus.active.effects, stressEffects.slice(0, 4))
  assert.equal(stressStatus.active.dependencies[0].effects[0], realEffect)
  assert.equal(stressStatus.active.results[0].effects[0], realEffect)
  assert.equal(stressStatus.settlement.effects[0], realEffect)
  assert.equal(stressStatus.settlement.dossier, realDossier)
  assert.equal(stressStatus.deferred[0].dossier, realDossier)
  assert.ok(stressStatus.active.question.endsWith('…'))
  assert.ok(stressStatus.settlement.invalidated.every(reason => reason.length > 80))
  assert.equal(science.progress({ ...resolveQuestion, og_only: true }).ok, false)
  const parentId = science.progress(resolveQuestion).active.id
  assert.equal(science.progress({ action: 'settle', id: parentId, og_only: true, dossier: 'docs/p.md' }, proof).ok, false)
  const badId = science.observe(parentId, {}, withScope(resolveResult('gl', 'gl-live', { disposition: 'divergent' }), resolveScope.entry, null, '-bad'), true)
  science.observe(parentId, {}, resolveResult('gl', 'gl-live'), true)
  assert.equal(science.progress({ action: 'settle', id: parentId, og_only: true, dossier: 'docs/p.md' }, proof).ok, false)
  science.observe(parentId, { supersedes: [badId], reason: 'fixed O/G' }, resolveResult('gl', 'gl-live'), true)
  // 2) Nested dependency: child og_only -> parent advances O/G -> blocked from full ogm until child completes M.
  const childScope = { ...resolveScope, entry: '0x123' }
  const childId = science.progress({ ...resolveQuestion, action: 'depend', id: parentId,
    reason: 'Prerequisite G behavior', scope: childScope, effects: ['dep-effect'] }).active.id
  const childObs = (l, r) => science.observe(childId, {}, withScope(resolveResult(l, r, { effects: ['dep-effect'] }), '0x123', null, '-dep'), true)
  childObs('gl', 'gl-live')
  const childOg = science.progress({ action: 'settle', id: childId, og_only: true, dossier: 'docs/child.md' }, proof)
  assert.deepEqual([childOg.ok, childOg.settlement.correspondence, childOg.settlement.metal_correspondence,
    childOg.settlement.provenance, childOg.active.id], [true, 'og', 'unestablished', 'reviewed', parentId])
  assert.equal(science.progress({ action: 'advance', id: parentId }, proof).ok, true)
  for (const [l, r] of [['gl', 'metal-live'], ['gl-live', 'metal-live']]) science.observe(parentId, {}, resolveResult(l, r), true)
  assert.match(science.progress({ action: 'settle', id: parentId, dossier: 'docs/p.md' }, proof).missing.join(' '), /dep-effect/)
  assert.equal(science.progress({ ...resolveQuestion, action: 'depend', id: parentId,
    reason: 'Complete child Metal', scope: childScope, effects: ['dep-effect'] }).active.id, childId)
  assert.equal(science.progress({ action: 'advance', id: childId }, proof).ok, true)
  childObs('gl', 'metal-live'); childObs('gl-live', 'metal-live')
  assert.equal(science.progress({ action: 'settle', id: childId, dossier: 'docs/child.md' }, proof).active.id, parentId)
  assert.equal(science.progress({ action: 'advance', id: parentId }, proof).ok, true)
  const fullParent = science.progress({ action: 'settle', id: parentId, dossier: 'docs/p.md' }, proof)
  assert.deepEqual([fullParent.ok, fullParent.settlement.correspondence, fullParent.active], [true, 'ogm', null])
  // 3) Root og_only: status skips proof worker, blocks update_goal(complete), permits checkpoint & next open, reopens on invalid O/G.
  let ogValid = true, proofCalls = 0
  const worker = spec => {
    const idx = spec.argv.indexOf('--progress')
    if (idx >= 0) {
      proofCalls += 1
      const plan = JSON.parse(spec.argv[idx + 1])
      return settledWorker({ disposition: 'exact',
        applicable: plan.records.filter(() => ogValid).map(r => r.id),
        rejected: ogValid ? {} : Object.fromEntries(plan.records.map(r => [r.id, 'G changed'])) }, { exitCode: 0, signal: null })()
    }
    if (spec.argv.includes('tools.capture') || spec.argv.includes('tools.trace'))
      return settledWorker({ ok: true, operational: { ok: true, settled: true, problems: [] } }, { exitCode: 0, signal: null })()
    if (spec.argv.includes('tools.evidence'))
      return settledWorker({ diagnostic: true, evidence_root: '/e', inspector_source: { head: COMMIT } }, { exitCode: 0, signal: null })()
    return settledWorker(withScope(resolveResult('gl', 'gl-live', { effects: ['clear-target-pixels', 'resolve-header-preservation'] }), '0x15ea552', '0x146e986'), { exitCode: 0, signal: null })()
  }
  const h = sessionHarness(t, { integrationCommit: COMMIT, worker, live: { capture: captureFixture({ exe: ['/exe', 'e'], library: ['/obs', 'o'] },
    { path: '/candidate/.build/x86_64/libeu4-metal-live.dylib', root: '/candidate/.build', workspace: '/candidate' }) } })
  t.after(() => h.finishWriters())
  const flow = flowFor(h); assert.equal((await flow.admit(1)).kind, 'enter')
  const exec = (name, args) => h.mounted.get(name).execute(args, { agent: flow.agent })
  const guard = (name, args) => sessionGuard(h)({ agent: flow.agent, name, arguments: args })
  const gId = (await exec('eu4_progress', { ...resolveQuestion, effects: ['clear-target-pixels', 'resolve-header-preservation'],
    scope: { ...resolveScope, entry: '0x15ea552', caller: '0x146e986' } })).active.id
  for (const name of ['dsh-trace-original', 'dsh-trace-candidat']) fs.mkdirSync(path.join(h.root, 'evidence', 'research', name), { recursive: true })
  await exec('eu4_live_compare', { reference: 'evidence:dsh-trace-original', candidate: 'evidence:dsh-trace-candidat', reviewed: true })
  // During O/G, read-only Metal evidence discovery stays available without the proof worker; normal Metal execution is refused.
  proofCalls = 0
  const inspected = await exec('eu4_inspect', { kind: 'metal-capture', mode: 'metal-live' })
  assert.deepEqual([inspected.diagnostic, proofCalls], [true, 0])
  await assert.rejects(exec('eu4_capture', { mode: 'metal-live',
    selection: { start_clear: 1, caller_rva: 0x146e986 } }), /O\/G/)
  assert.equal(proofCalls, 1)
  assert.equal((await exec('eu4_progress', { action: 'advance', id: gId })).active.stage, 'metal')
  // Matching vs unrelated normal Metal admission; exploratory diagnostics stay permitted.
  assert.equal((await exec('eu4_trace', { mode: 'metal-live', function: '_GfxClear', rva: '0x015ea552', caller_rva: '0x146e986', replacement: 'sym' })).ok, true)
  assert.equal((await exec('eu4_capture', { mode: 'metal-live', selection: { start_clear: 1, caller_rva: 0x146e986 } })).ok, true)
  for (const [tool, args, pat] of [
    ['eu4_trace', { mode: 'metal-live', function: '_GfxDraw', rva: '0x15ea789', caller_rva: '0x146e986', replacement: 'sym' }, /entry does not match/],
    ['eu4_trace', { mode: 'metal-live', function: '_GfxClear', rva: '0x15ea552', caller_rva: '0x999', replacement: 'sym' }, /caller does not match/],
    ['eu4_capture', { mode: 'metal-live', selection: { function: '_GfxResolve', caller_rva: 0x146e986, occurrence: 1, resource: 'destination', phase: 'after' } }, /entry does not match/],
    ['eu4_capture', { mode: 'metal-live', selection: { start_clear: 1, caller_rva: 0x999 } }, /caller does not match/],
  ]) await assert.rejects(exec(tool, args), pat)
  assert.equal((await exec('eu4_trace', { mode: 'metal-live', function: '_GfxDraw', rva: '0x15ea789', replacement: 'sym', explore: 'diagnose draw' })).ok, true)
  assert.equal((await exec('eu4_capture', { mode: 'metal-live', selection: { start_clear: 1, caller_rva: 0x999 }, explore: 'diagnose clear' })).ok, true)
  // Prepared normal Metal cannot reuse active investigation scope authorization; exploration stays available.
  proofCalls = 0
  await exec('eu4_capture', { request: 'prepared' })
  assert.deepEqual([JSON.parse(h.spawned.at(-1).argv.at(-1)).scientificMetal, proofCalls], [false, 0])
  await exec('eu4_capture', { request: 'prepared', explore: 'diagnose prepared metal' })
  assert.deepEqual([JSON.parse(h.spawned.at(-1).argv.at(-1)).scientificMetal, proofCalls], [true, 0])
  const settledOg = await exec('eu4_progress', { action: 'settle', id: gId, og_only: true, dossier: 'docs/clear.md' })
  assert.deepEqual([settledOg.ok, settledOg.settlement.correspondence, settledOg.settlement.metal_correspondence], [true, 'og', 'unestablished'])
  proofCalls = 0
  const st = await exec('eu4_progress', { action: 'status' })
  assert.deepEqual([st.ok, st.active, st.settlement.correspondence, st.settlement.metal_correspondence, st.settlement.applicable, proofCalls],
    [true, null, 'og', 'unestablished', true, 1])
  assert.match(guard('update_goal', { action: 'complete' }), /O\/G correspondence only/)
  // Normal round checkpoint & continuation proceed cleanly on og_only settlement.
  const baseHead = git(h.workspace, 'rev-parse', 'HEAD')
  write(h.workspace, 'docs/og-note.md', 'og progress\n')
  flow.end(1); await flushSession(h, flow.agent)
  assert.notEqual(h.launch().settled, baseHead)
  assert.equal((await flow.admit(2)).kind, 'enter')
  assert.equal(h.launch().science.settlement.correspondence, 'og')
  assert.match(guard('update_goal', { action: 'complete' }), /O\/G correspondence only/)
  // Invalid O/G marks og_only settlement non-applicable without resurrecting; next G question opens freely & blocks exploratory exact M.
  assert.equal(guard('edit', { file_path: 'renderer/a.c' }), undefined)
  ogValid = false
  assert.equal((await flow.admit(3)).kind, 'enter')
  assert.equal(h.launch().science.questions.length, 0)
  assert.deepEqual([h.launch().science.settlement.id, h.launch().science.settlement.rejection_reasons],
    [gId, ['G changed']])
  const nextQ = await exec('eu4_progress', { ...resolveQuestion, scope: { ...resolveScope, entry: '0x15e9db2' } })
  assert.deepEqual([nextQ.ok, nextQ.active.stage], [true, 'og'])
  assert.equal((await exec('eu4_trace', { mode: 'metal-live', function: '_GfxCreateRasterizerState', rva: '0x15e9db2', replacement: 'sym', explore: 'probe raster' })).ok, true)
  await assert.rejects(exec('eu4_trace', { mode: 'metal-live', function: '_GfxCreateRasterizerState', rva: '0x15e9db2', replacement: 'sym' }), /O\/G/)
  assert.equal(scientificProgress(h.launch().science, () => {}).observe(nextQ.active.id, {}, withScope(resolveResult('gl', 'metal-live'), '0x15e9db2'), true), undefined)
})
