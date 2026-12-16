/** Native tool routing, result admission, checkpoint sequencing and closure. */
import assert from 'node:assert/strict'
import { execFileSync } from 'node:child_process'
import fs from 'node:fs'
import os from 'node:os'
import path from 'node:path'
import test from 'node:test'

import { apply } from '../index.js'
import { checkpoint } from '../session.js'
import { mountTools } from '../tools.js'

const INFRA = path.resolve(path.dirname(new URL(import.meta.url).pathname), '../../..')
const PYTHON = process.env.EU4_DSH_PYTHON ?? '/usr/bin/python3'
const VALIDATOR = '/validator'
const COMMIT = 'a'.repeat(40), SETTLED = 'b'.repeat(40)
const tick = () => new Promise(resolve => setImmediate(resolve))
const binding = path => ({ path, root: '/candidate/.build', workspace: '/candidate' })
const captureFixture = (files = { exe: ['/original', 'exe-sha'] }, candidate) => ({
  procedure: '/procedure', deadline: 100, limit: 120, workspace: '/candidate',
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
  const mounted = new Map(), spawned = [], confined = []
  const services = {
    sandboxPolicy: { resolve: () => ({ mode: 'workspace-write', workspaceRoot: workspace }) },
    sandbox: { confine: async argv => {
      options.onConfine?.()
      if (options.confineGate) await options.confineGate
      confined.push(argv)
      return { argv }
    } },
    subprocess: { spawn(spec) {
      spawned.push(spec)
      const option = value => typeof value === 'function' ? value(spec) : value
      return { done: Promise.resolve({ exitCode: option(options.exitCode) ?? 0,
          signal: options.signal ?? null }),
        collected: { stdout: { readFrom: () => ({ text: option(options.stdout) ?? '{}',
            lossy: !!options.lossy }) },
          stderr: { readFrom: () => ({ text: options.stderr ?? '', lossy: false }) } },
        waitForExit: () => Promise.resolve(true) }
    } },
  }
  const ctx = { logger: { info() {} }, effect: fn => fn(), get: name => services[name],
    tools: { register: definition => { mounted.set(definition.name, definition); return () => {} } } }
  const session = { owns: () => true, open: () => true,
    signal: () => options.sessionSignal ?? new AbortController().signal,
    qualificationTarget: async () => SETTLED }
  mountTools(ctx, { python: PYTHON,
    roots: { candidate: workspace, integration: INFRA, validator: VALIDATOR },
    validatorCommit: COMMIT, evidenceRoot: evidence,
    qualifierEnvironment: { PATH: '/usr/bin:/bin', HOME: root, TMPDIR: root }, session,
    live: options.live ?? null })
  return { root, workspace, evidence, spawned, confined, execute: (name, args) => mounted.get(name).execute(args,
    { agent: {}, signal: new AbortController().signal }) }
}

const COMPARE = { reference: 'evidence/ref.bgra', actual: '.build/result.bgra', width: 16,
  height: 1, reference_layout: 'BGRA8', reference_origin: 'lower_left',
  actual_layout: 'BGRA8', actual_origin: 'top_left' }

test('eu4_function_compare routes from the candidate workspace', async t => {
  const routing = toolHarness(t)
  const p = value => path.join(routing.workspace, value)
  fs.writeFileSync(p('in'), '{}')
  await routing.execute('eu4_function_compare', { function: 'gfx_set_constant_buffer',
    experiment: 'in', observation: 'in', host: '.build/host', out: '.build/diff' })
  const spawn = routing.spawned.at(-1)
  assert.equal(spawn.cwd, routing.workspace)
  assert.deepEqual(spawn.argv.slice(0, 6),
    [PYTHON, '-E', '-s', '-B', '-m', 'tools.function_differential'])
  assert.deepEqual(spawn.argv.slice(6), ['--function', 'gfx_set_constant_buffer',
    '--experiment', p('in'), '--out', p('.build/diff'), '--observation', p('in'),
    '--host', p('.build/host')])
  assert.equal(routing.confined.length, 1)
})

test('eu4_trace requires the operator-bound launch envelope', async t => {
  const routing = toolHarness(t)
  await assert.rejects(
    routing.execute('eu4_trace', { function: 'GfxCreateDepthStencilState', rva: '0x15e9d61',
      mode: 'gl' }),
    /operator-bound live launch envelope is absent/)
})

test('eu4_trace constructs each execution configuration explicitly', async t => {
  const capture = captureFixture({ exe: ['/original', 'exe-sha'],
    library: ['/approved', 'lib-sha'], placement: ['/placement.dylib', 'p'],
    isolate: ['/isolate.dylib', 'i'], window_probe: ['/probe', 'w'] },
  binding('/candidate/.build/metal.dylib'))
  const live = { capture,
    candidateGl: binding('/candidate/.build/x86_64/libeu4-gl-live.dylib') }
  const routing = toolHarness(t, { live })
  const traceBase = { ...capture }
  delete traceBase.candidate
  await assert.rejects(routing.execute('eu4_trace', { function: 'f', rva: '0x15e9d61',
    mode: 'gl-live' }), /replacement is required/)
  await assert.rejects(routing.execute('eu4_trace', { function: 'f', rva: '0x15e9d61',
    mode: 'gl', memory: [''] }), /array of strings/)
  await assert.rejects(routing.execute('eu4_trace', { function: 'f', rva: '0x15e9d61',
    mode: 'gl', memory: 'not-json' }), /array of strings/)

  const association = path.join(routing.evidence, 'research', 'association')
  fs.mkdirSync(association, { recursive: true })
  const base = ['--function', '_GfxCreateDepthStencilState', '--rva', '0x15e9d61']
  const observe = (registers, memory) => [
    ...registers.flatMap(register => ['--observe-register', register]),
    ...memory.flatMap(selector => ['--observe-memory', selector])]
  const cases = [
    { input: { function: '_GfxCreateDepthStencilState', rva: '0x15e9d61', mode: 'gl',
        memory: JSON.stringify(['description=rsi:0:40']),
        registers: JSON.stringify(['rdi', 'rsi', 'rax']) },
      operator: { ...traceBase, candidate: undefined },
      args: [...base, '--mode', 'gl',
        ...observe(['rdi', 'rsi', 'rax'], ['description=rsi:0:40'])] },
    { input: { function: '_GfxCreateDepthStencilState', rva: '0x15e9d61', mode: 'gl-live',
        replacement: 'eu4_gl_live_create_depth_stencil_state', registers: ['rsi', 'rax'],
        memory: ['description=rsi:0:40', 'object@exit=rax:0:76'], invocation: 1, count: 1 },
      operator: { ...traceBase, candidate: live.candidateGl, candidateRole: 'gl' },
      args: [...base, '--mode', 'gl-live', '--replacement-symbol',
        'eu4_gl_live_create_depth_stencil_state',
        ...observe(['rsi', 'rax'], ['description=rsi:0:40', 'object@exit=rax:0:76']),
        '--invocation', '1', '--count', '1'] },
    { input: { function: '_GfxCreateDepthStencilState', rva: '0x15e9d61', mode: 'metal-live',
        replacement: 'eu4_metal_live_create_depth_stencil_state', registers: ['rsi', 'rax'],
        memory: ['description=rsi:0:40', 'object@exit=rax:0:76'],
        prepared_association: 'evidence:association' },
      operator: { ...traceBase, candidate: capture.candidate, candidateRole: 'metal' },
      args: [...base, '--mode', 'metal-live', '--replacement-symbol',
        'eu4_metal_live_create_depth_stencil_state',
        ...observe(['rsi', 'rax'], ['description=rsi:0:40', 'object@exit=rax:0:76']),
        '--prepared-association', association] },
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
})

test('eu4_trace refuses a Metal observation without the authorized candidate', async t => {
  const capture = captureFixture()
  const routing = toolHarness(t, { live: { capture } })
  await assert.rejects(routing.execute('eu4_trace', { function: 'f', rva: '0x15e9d61',
    mode: 'metal-live', replacement: 'eu4_metal_live_create_depth_stencil_state' }),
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
        ok: true, mode: 'metal-live', status: 'observed',
        evidence_tier: 'authentic-candidate',
        acquisition: path.join(routing.evidence, 'research', 'dsh-trace-metal-guard'),
        selectors: { function: option('--function'), rva: option('--rva'),
          invocation: 1, count: 1,
          replacement: { symbol: 'eu4_metal_live_create_depth_stencil_state' } },
        operational: { ok: true, problems: [], execution_outcome: 'completed' },
        scientific: { status: 'observed', problems: [], diagnostics: [],
          metal: { status: 'stopped', boundary: '_GfxNewBoundary',
            boundary_rva: '0x15ed123',
            boundary_kind: 'expected_unsupported_engine_boundary',
            boundary_disposition: 'expected_unsupported_engine_boundary',
            init_succeeded: true, context_active: true, shutdown_entered: false,
            shutdown_completed: false } },
      })
      const candidate = option('--mode') === 'gl-live'
      return JSON.stringify({
        ok: true, mode: option('--mode'), status: 'observed',
        evidence_tier: candidate ? 'authentic-candidate' : 'authentic-original',
        acquisition: path.join(routing.evidence, 'research', candidate
          ? 'dsh-trace-candidate' : 'dsh-trace-reference'),
        selectors: { function: option('--function'), rva: option('--rva'),
          invocation: Number(option('--invocation')), count: Number(option('--count')) },
        operational: { ok: true, problems: [], execution_outcome: 'completed' },
        scientific: { status: 'observed', problems: [], diagnostics: [] },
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

test('eu4_live_compare admits retained evidence references only', async t => {
  const routing = toolHarness(t)
  for (const name of ['dsh-trace-a', 'dsh-trace-b']) {
    write(routing.evidence, `research/${name}/native/request.json`, '{}')
  }
  await routing.execute('eu4_live_compare', { reference: 'evidence:dsh-trace-a',
    candidate: 'evidence:dsh-trace-b', out: '.build/live' })
  const spawn = routing.spawned.at(-1)
  assert.equal(spawn.cwd, routing.workspace)
  const evidence = routing.evidence
  assert.deepEqual(spawn.argv.slice(6), ['--reference', path.join(evidence, 'research/dsh-trace-a'),
    '--candidate', path.join(evidence, 'research/dsh-trace-b'),
    '--out', path.join(routing.workspace, '.build/live')])
  await assert.rejects(routing.execute('eu4_live_compare',
    { reference: 'evidence:../outside', candidate: 'evidence:a', out: 'out' }),
  /admitted diagnostic reference/)
  await assert.rejects(routing.execute('eu4_live_compare',
    { reference: '.build/forged', candidate: 'evidence:a', out: 'out' }),
  /retained acquisition/)
})

test('eu4_capture confines request selection and forwards only the operator binding', async t => {
  const capture = { modes: ['gl', 'metal-live'], limit: 50, deadline: 120,
    candidate: { path: '/candidate/.build/x86_64/libeu4-metal-live.dylib', root: '/candidate/.build' },
    files: { library: ['/approved', 'digest'] } }
  const candidateGl = { path: '/candidate/.build/x86_64/libeu4-gl-live.dylib',
    root: '/candidate/.build', workspace: '/candidate' }
  await assert.rejects(toolHarness(t).execute('eu4_capture', { request: 'prepared' }), /configuration is absent/)
  const routing = toolHarness(t, { live: { capture, candidateGl } })
  await assert.rejects(routing.execute('eu4_capture', { request: '/outside' }), /candidate-relative/)
  await routing.execute('eu4_capture', { request: 'prepared', operator: { mode: 'gl', limit: 999 },
    candidate: { path: '/evil' }, modes: ['gl'] })
  assert.deepEqual(routing.spawned[0].argv, [PYTHON, '-E', '-s', '-B', '-m', 'tools.capture',
    'acquire', path.join(routing.workspace, 'prepared'),
    JSON.stringify({ ...capture, candidateGl })])
})

test('the four tools route to one module at the correct root', async t => {
  setEnv(t, 'G1_SENTINEL', 'leak')
  const routing = toolHarness(t, { stdout: '{"status":"present"}' })
  const p = value => path.join(routing.workspace, value)
  fs.writeFileSync(p('in'), '{}')
  fs.symlinkSync(routing.evidence, p('external'))
  fs.symlinkSync(p('missing'), p('dangling'))
  for (const [name, args, module, cwd, expected] of [
    ['eu4_research', { operation: 'decompile', target: 'f', offset: 1, limit: 2, timeout: 3, out: 'out/r' },
      'tools.research', routing.workspace, ['decompile', 'f', '--offset', '1', '--limit', '2', '--timeout', '3', '--out', p('out/r')]],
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
  ]) {
    await routing.execute(name, args)
    const spawn = routing.spawned.at(-1)
    assert.deepEqual(spawn.argv.slice(0, 6), [PYTHON, '-E', '-s', '-B', '-m', module])
    assert.deepEqual(spawn.argv.slice(6), expected)
    assert.equal(spawn.cwd, cwd)
    assert.equal(spawn.env.G1_SENTINEL, undefined)
    assert.equal(routing.confined.length, routing.spawned.length)
  }
  await routing.execute('eu4_inspect', {})
  assert.equal(routing.spawned.at(-1).cwd, routing.workspace)
  assert.deepEqual(routing.spawned.at(-1).argv.slice(0, 6),
    [PYTHON, '-E', '-s', '-B', '-m', 'tools.evidence'])
  assert.deepEqual(routing.spawned.at(-1).argv.slice(6), [])
  await routing.execute('eu4_emulate', { request: 'req', out: 'evidence-artifact' })
  assert.deepEqual(routing.spawned.at(-1).argv.slice(6),
    ['--request', p('req'), '--out', p('evidence-artifact')])
  await routing.execute('eu4_inspect', { limit: 5, offset: 5 })
  assert.deepEqual(routing.spawned.at(-1).argv.slice(6),
    ['--limit', '5', '--offset', '5'])
  await routing.execute('eu4_inspect', { input: 'in', limit: 2, offset: 3 })
  assert.deepEqual(routing.spawned.at(-1).argv.slice(6),
    ['--input', p('in'), '--limit', '2', '--offset', '3'])
  await routing.execute('eu4_inspect', { input: 'in', operation: 5 })
  assert.deepEqual(routing.spawned.at(-1).argv.slice(0, 6),
    [PYTHON, '-E', '-s', '-B', '-m', 'tools.workload_view'])
  assert.deepEqual(routing.spawned.at(-1).argv.slice(6),
    ['--input', p('in'), '--operation', '5'])
  await routing.execute('eu4_inspect', { input: 'evidence:workload', resource: 'r' })
  assert.deepEqual(routing.spawned.at(-1).argv.slice(6),
    ['--input', path.join(routing.evidence, 'research', 'workload'), '--resource', 'r'])
  await routing.execute('eu4_replay', { backend: 'gl', input: 'evidence:workload',
    out: '.build/evidence-replay' })
  assert.deepEqual(routing.spawned.at(-1).argv.slice(6), [
    '--backend', 'gl', '--input', path.join(routing.evidence, 'research', 'workload'),
    '--out', p('.build/evidence-replay')])
  await routing.execute('eu4_translate', { input: 'evidence:workload',
    out: '.build/evidence-translate' })
  assert.deepEqual(routing.spawned.at(-1).argv.slice(6), [
    '--input', path.join(routing.evidence, 'research', 'workload'),
    '--out', p('.build/evidence-translate')])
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
  assert.deepEqual(routing.spawned.at(-1).argv.slice(6), [
    '--reference-manifest', p('in'),
    '--actual-manifest', p('in'),
    '--first-operation', '0', '--operation-count', '7'])
  // Mixed modes are forwarded verbatim: the scientific owner decides, not JS.
  await routing.execute('eu4_compare', { ...COMPARE, reference: 'evidence:diagnostic.bgra',
    first_operation: 0 })
  assert.ok(routing.spawned.at(-1).argv.includes('--first-operation'))
  assert.ok(routing.spawned.at(-1).argv.includes(
    path.join(routing.evidence, 'research', 'diagnostic.bgra')))
  assert.equal(routing.spawned.length, 15)
  for (const [key, value] of [['input', p('in')], ['input', '../evidence'],
    ['input', 'external'], ['out', 'external/absent/output'], ['input', 'dangling']]) {
    await assert.rejects(routing.execute('eu4_replay', {
      backend: 'gl', input: 'in', out: '.build/new', [key]: value,
    }), /candidate-relative path/)
  }
  await assert.rejects(routing.execute('eu4_translate', { input: 'in', out: '../evidence' }),
    /candidate-relative path/)
  await assert.rejects(routing.execute('eu4_compare', {
    ...COMPARE, reference_manifest: '../evidence/q.json' }), /candidate-relative path/)
  await assert.rejects(routing.execute('eu4_compare', {
    ...COMPARE, reference: 'evidence:../workloads/offscreen' }), /diagnostic reference/)
  await assert.rejects(routing.execute('eu4_inspect', { input: 'evidence:absent.bgra' }),
    /diagnostic reference/)
  assert.equal(routing.spawned.length, 15)
  setEnv(t, 'JAVA_HOME', '/java')
  const harness = toolHarness(t, { stdout: '{"verdict":"pass","report":"/reports/q.json"}' })
  const result = await harness.execute('eu4_qualify', { case: 'synthetic-gl',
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
  assert.deepEqual(result, { verdict: 'pass', report: '/reports/q.json' })
})

test('scientific results survive disagreement but not malformed execution', { timeout: 10_000 }, async t => {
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
  let release, prepared
  const gate = new Promise(resolve => { release = resolve })
  const preparation = new Promise(resolve => { prepared = resolve })
  const controller = new AbortController()
  const delayed = toolHarness(t, { sessionSignal: controller.signal, confineGate: gate,
    onConfine: prepared })
  const pending = delayed.execute('eu4_compare', COMPARE)
  await preparation
  controller.abort(); release()
  await assert.rejects(pending)
  assert.equal(delayed.spawned.length, 0)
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
  git(repo, 'add', '.gitignore', 'AGENTS.md')
  git(repo, '-c', 'user.name=T', '-c', 'user.email=t@t', 'commit', '-qm', 'start')
  git(repo, 'worktree', 'add', '-qb', 'candidate', workspace)
  const gitDir = git(workspace, 'rev-parse', '--absolute-git-dir')
  const head = git(workspace, 'rev-parse', 'HEAD')
  return { root, workspace, gitDir, head, config: { workspace, branch: 'candidate', gitDir, head } }
}

function agentFor(workspace, cancel = () => {}, id = 'fixture') {
  return { session: { id, header: { cwd: workspace }, snapshotEvents: () => [] },
    status: 'running', cancel }
}

function sessionHarness(t, { seconds = 30, failSettlement = false, goal, repo = repository(t),
  stopPath = path.join(repo.root, 'stopped') } = {}) {
  const evidence = path.join(repo.root, 'evidence')
  fs.mkdirSync(evidence, { recursive: true })
  const recordPath = path.join(path.dirname(stopPath),
    `launch-${path.basename(stopPath).replace(/^stopped-/, '')}.json`)
  const launchFacts = { id: path.basename(stopPath).replace(/^stopped-/, ''),
    candidate: { path: repo.workspace, branch: 'candidate', head: repo.head },
    validator: { path: VALIDATOR, commit: COMMIT },
    envelope: { minutes: 30, deadline: '2026-12-16T12:00:00Z', live: false, ceiling: 51740 },
    locations: { evidence, home: repo.root, sessions: path.join(repo.root, 'sessions') },
    disposition: 'awaiting_submission' }
  fs.writeFileSync(recordPath, JSON.stringify(launchFacts, null, 2) + '\n')
  let currentGoal = goal
  const disposers = [], handlers = new Map(), guards = [], waits = [], spawned = [], jobs = []
  let disarmed = 0, cancelled = 0
  const policy = { mode: 'workspace-write', workspaceRoot: repo.workspace }
  const services = {
    sandboxPolicy: { resolve: () => policy },
    sandbox: { confine: async argv => ({ argv }) },
    subprocess: { spawn(spec) {
      spawned.push(spec)
      let finish
      const exit = new Promise(resolve => { finish = resolve })
      waits.push(() => finish(!failSettlement))
      return { done: Promise.resolve({ exitCode: 0, signal: null }), collected: {},
        waitForExit: () => { spec.called = (spec.called ?? 0) + 1; return exit } }
    } },
    jobs: {
      list: () => jobs.filter(job => job.finishedAt === undefined),
      kill: id => { const job = jobs.find(item => item.id === id); if (job) job.killed = true },
      wait: async id => { const job = jobs.find(item => item.id === id); if (job) job.finishedAt = Date.now() },
    },
    terminals: { list: () => [] },
  }
  const ctx = { logger: { info() {}, error() {} }, effect: fn => { disposers.push(fn()) },
    get: name => services[name],
    tools: { register: () => () => {}, guard: fn => { guards.push(fn); return () => {} } },
    goals: { disarm: () => { disarmed += 1 }, get: () => currentGoal },
    agents: { currentInitiator: () => undefined },
    sessions: { flush: session => handlers.get('session/flush')(session) },
    on: (name, handler) => handlers.set(name, handler) }
  t.after(() => { for (const dispose of disposers.reverse()) dispose?.() })
  const api = apply(ctx, { python: PYTHON, infra: INFRA, validator: VALIDATOR, validatorCommit: COMMIT,
    evidenceRoot: evidence, qualifierEnvironment: { PATH: '/usr/bin:/bin', HOME: repo.root, TMPDIR: repo.root },
    native: { workspace: repo.workspace, branch: 'candidate', gitDir: repo.gitDir, head: repo.head,
      deadline: String(Date.now() / 1000 + seconds), stopPath } })
  return { ...repo, repo, api, handlers, guards, spawned, jobs, policy, runtime: services.subprocess,
    recordPath, launchFacts, setGoal: value => { currentGoal = value },
    disarmed: () => disarmed, cancelled: () => cancelled, cancel: () => { cancelled += 1 },
    finishWriters: () => waits.forEach(finish => finish()) }
}

test('one changed round settles, checkpoints, admits and exposes the settled target', async t => {
  const h = sessionHarness(t)
  const agent = agentFor(h.workspace, h.cancel)
  const enter = async () => ({ kind: 'enter' })
  const admit = h.handlers.get('agent/pre-step')
  const end = turn => h.handlers.get('session/event')(agent.session,
    { type: 'turn/end', data: { turn, reason: { kind: 'stop' } } })
  assert.equal(await h.api.qualificationTarget(), h.head)
  assert.equal((await admit({ agent, turn: 1 }, enter)).kind, 'enter')
  assert.equal((await admit({ agent: agentFor(h.workspace), turn: 1 }, enter)).kind, 'reject')
  h.policy.mode = 'danger-full-access'
  assert.match(h.guards.at(-1)({ agent, name: 'bash', arguments: {} }), /confined/)
  h.policy.mode = 'workspace-write'
  h.policy.additionalWritableRoots = ['/tmp']
  assert.match(h.guards.at(-1)({ agent, name: 'bash', arguments: {} }), /confined/)
  delete h.policy.additionalWritableRoots
  assert.match(h.guards.at(-1)({ agent, name: 'bash', arguments: { run_in_background: true } }), /foreground/)
  for (const name of ['eu4_replay', 'eu4_capture', 'eu4_live_compare']) assert.equal(h.guards.at(-1)({ agent, name, arguments: {} }), undefined)
  assert.match(h.guards.at(-1)({ agent, name: 'eu4_unbound', arguments: {} }) ?? '', /confined foreground/)
  const baseline = git(h.workspace, 'rev-parse', 'HEAD')
  h.runtime.spawn({})
  h.jobs.push({ id: 'active' })
  const roundSignal = h.api.signal()
  write(h.workspace, 'renderer/probe.c', 'int probe;')
  write(h.workspace, 'tools/shader_translate.py', '# translator\n')
  await assert.rejects(h.api.qualificationTarget(), /clean candidate worktree/)
  end(1)
  const flushing = Promise.all([h.handlers.get('session/flush')(agent.session),
    h.handlers.get('session/flush')(agent.session)])
  const nextRound = admit({ agent, turn: 2 }, enter)
  assert.equal(await Promise.race([nextRound.then(() => 'entered'), tick().then(() => 'pending')]), 'pending')
  assert.equal(roundSignal.aborted, true)
  assert.equal(git(h.workspace, 'rev-parse', 'HEAD'), baseline)
  h.finishWriters()
  await flushing
  assert.equal((await nextRound).kind, 'enter')
  assert.equal(git(h.workspace, 'rev-list', '--count', `${baseline}..HEAD`), '1')
  assert.deepEqual(git(h.workspace, 'show', '--pretty=format:', '--name-only', 'HEAD').split('\n').sort(),
    ['renderer/probe.c', 'tools/shader_translate.py'])
  assert.equal(h.spawned[0].called, 1)
  assert.equal(h.jobs[0].killed, true)
  assert.ok(h.jobs[0].finishedAt)
  const checkpointed = git(h.workspace, 'rev-parse', 'HEAD')
  assert.equal(await h.api.qualificationTarget(), checkpointed)
  end(2)
  await h.handlers.get('session/flush')(agent.session)
  assert.equal(git(h.workspace, 'rev-parse', 'HEAD'), checkpointed)
  assert.equal((await admit({ agent, turn: 3 }, enter)).kind, 'enter')
  write(h.workspace, 'excluded.bin', 'refuse')
  end(3)
  await assert.rejects(h.handlers.get('session/flush')(agent.session), /outside the admitted scope/)
  assert.equal((await admit({ agent, turn: 4 }, enter)).kind, 'reject')
  assert.ok(fs.existsSync(path.join(h.workspace, 'excluded.bin')))
})

test('checkpoint admission refuses dangling links, gitlinks and moved history', async t => {
  const repo = repository(t)
  fs.mkdirSync(path.join(repo.workspace, 'renderer'))
  fs.symlinkSync('/missing-target', path.join(repo.workspace, 'renderer', 'link'))
  await assert.rejects(checkpoint(repo.config, 'probe', repo.head), /symlink/)
  fs.rmSync(path.join(repo.workspace, 'renderer', 'link'))
  const nested = path.join(repo.workspace, 'renderer', 'sub')
  fs.mkdirSync(nested); git(nested, 'init', '-q')
  write(nested, 'file', 'nested')
  git(nested, 'add', '.'); git(nested, '-c', 'user.name=T', '-c', 'user.email=t@t', 'commit', '-qm', 'nested')
  await assert.rejects(checkpoint(repo.config, 'probe', repo.head), /staged symlink or gitlink/)
  assert.equal(git(repo.workspace, 'rev-parse', 'HEAD'), repo.head)
  git(repo.workspace, 'reset', '-q')
  fs.rmSync(nested, { recursive: true, force: true })
  git(repo.workspace, '-c', 'user.name=T', '-c', 'user.email=t@t', 'commit', '--allow-empty', '-qm', 'unexpected')
  await assert.rejects(checkpoint(repo.config, 'probe', repo.head), /branch-history change/)
})

test('candidate integration changes persist while proposals leave instructions inactive', async t => {
  const h = sessionHarness(t)
  const agent = agentFor(h.workspace, h.cancel)
  const enter = async () => ({ kind: 'enter' })
  const admit = h.handlers.get('agent/pre-step')
  const end = turn => h.handlers.get('session/event')(agent.session,
    { type: 'turn/end', data: { turn, reason: { kind: 'stop' } } })
  assert.equal((await admit({ agent, turn: 1 }, enter)).kind, 'enter')
  end(1)
  await h.handlers.get('session/flush')(agent.session)
  const baseline = git(h.workspace, 'rev-parse', 'HEAD')
  assert.equal((await admit({ agent, turn: 2 }, enter)).kind, 'enter')

  write(h.workspace, 'tools/probe.py', 'TOOL = 1\n')
  write(h.workspace, 'validation/probe.py', 'CHECK = 1\n')
  write(h.workspace, 'tests/probe.py', 'TEST = 1\n')
  write(h.workspace, 'dsh/plugin/probe.js', 'export const probe = 1\n')
  write(h.workspace, 'docs/proposal.md', '# proposal\n')
  write(h.workspace, 'docs/credentials-policy.md', '# policy\n')
  write(h.workspace, 'tools/build/feature.py', 'FEATURE = 1\n')
  write(h.workspace, '.build/diagnostics/result.bin', 'disposable')
  write(h.workspace, '.build/experiments/log.txt', 'disposable')
  assert.match(h.guards.at(-1)({ agent, name: 'write',
    arguments: { file_path: path.join(h.workspace, 'docs/agents.md') } }),
  /ordinary documentation/)
  assert.match(h.guards.at(-1)({ agent, name: 'edit',
    arguments: { file_path: path.join(h.workspace, 'tools/claude.local.md') } }),
  /ordinary documentation/)
  assert.equal(h.guards.at(-1)({ agent, name: 'write',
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

  const before = git(h.workspace, 'rev-parse', 'HEAD')
  assert.equal((await admit({ agent, turn: 3 }, enter)).kind, 'enter')
  write(h.workspace, 'docs/agents.md', 'proposed policy\n')
  end(3)
  await assert.rejects(h.handlers.get('session/flush')(agent.session),
    /outside the admitted scope/)
  assert.equal(git(h.workspace, 'rev-parse', 'HEAD'), before)
  fs.rmSync(path.join(h.workspace, 'docs/agents.md'))

  for (const [staged, rejection] of [
    ['dsh/plugin/node_modules/pkg/index.js', /outside the admitted scope/],
    ['tools/é.log', /generated or ignored/]]) {
    const generated = sessionHarness(t)
    const generatedAgent = agentFor(generated.workspace, generated.cancel)
    const generatedAdmit = generated.handlers.get('agent/pre-step')
    assert.equal((await generatedAdmit({ agent: generatedAgent, turn: 1 }, enter)).kind, 'enter')
    write(generated.workspace, staged, 'generated\n')
    git(generated.workspace, 'add', '-f', staged)
    generated.handlers.get('session/event')(generatedAgent.session,
      { type: 'turn/end', data: { turn: 1, reason: { kind: 'stop' } } })
    await assert.rejects(generated.handlers.get('session/flush')(generatedAgent.session),
      rejection)
    assert.equal(git(generated.workspace, 'rev-parse', 'HEAD'), generated.head)
  }

  const binary = sessionHarness(t)
  const binaryAgent = agentFor(binary.workspace, binary.cancel)
  assert.equal((await binary.handlers.get('agent/pre-step')(
    { agent: binaryAgent, turn: 1 }, enter)).kind, 'enter')
  write(binary.workspace, 'tools/compiled', Buffer.from([0, 1, 2, 0]))
  git(binary.workspace, 'add', '-f', 'tools/compiled')
  binary.handlers.get('session/event')(binaryAgent.session,
    { type: 'turn/end', data: { turn: 1, reason: { kind: 'stop' } } })
  await assert.rejects(binary.handlers.get('session/flush')(binaryAgent.session),
    /staged binary artifact/)
  assert.equal(git(binary.workspace, 'rev-parse', 'HEAD'), binary.head)
})

test('failed worker settlement closes admission', async t => {
  const h = sessionHarness(t, { failSettlement: true })
  const agent = agentFor(h.workspace, h.cancel)
  const admit = h.handlers.get('agent/pre-step')
  assert.equal((await admit({ agent, turn: 1 }, async () => ({ kind: 'enter' }))).kind, 'enter')
  const baseline = git(h.workspace, 'rev-parse', 'HEAD')
  write(h.workspace, 'renderer/unstable.c', 'int unstable;')
  h.runtime.spawn({})
  h.handlers.get('session/event')(agent.session, { type: 'turn/end', data: { turn: 1, reason: { kind: 'stop' } } })
  const flushing = h.handlers.get('session/flush')(agent.session)
  h.finishWriters()
  await assert.rejects(flushing, /did not confirm shutdown/)
  assert.equal(git(h.workspace, 'rev-parse', 'HEAD'), baseline)
  assert.equal((await admit({ agent, turn: 2 }, async () => ({ kind: 'enter' }))).kind, 'reject')
})

test('deadline and operator cancellation close admission through one settlement', { timeout: 10_000 }, async t => {
  for (const trigger of ['deadline', 'operator']) {
    const h = sessionHarness(t, { seconds: trigger === 'deadline' ? 0.3 : 30 })
    let cancelled
    const cancelledPromise = new Promise(resolve => { cancelled = resolve })
    const agent = agentFor(h.workspace, () => { h.cancel(); cancelled() })
    const enter = async () => ({ kind: 'enter' })
    const admit = h.handlers.get('agent/pre-step')
    assert.equal((await admit({ agent, turn: 1 }, enter)).kind, 'enter')
    h.runtime.spawn({})
    h.jobs.push({ id: 'active' })
    if (trigger === 'deadline') await cancelledPromise
    else h.handlers.get('session/event')(agent.session,
      { type: 'turn/end', data: { turn: 1, reason: { kind: 'aborted', reason: { kind: 'user' } } } })
    h.finishWriters()
    await tick()
    assert.equal(h.spawned[0].signal.aborted, true)
    assert.equal(h.jobs[0].killed, true)
    assert.equal(h.disarmed(), 1)
    assert.equal(h.cancelled(), trigger === 'deadline' ? 1 : 0)
    assert.equal(h.api.open(), false)
    assert.equal((await admit({ agent, turn: 2 }, enter)).kind, 'reject')
    assert.match(h.guards.at(-1)({ agent, name: 'eu4_qualify', arguments: {} }), /closed admission/)
  }
})

test('launch facts follow the admitted owner, goal and closed window', { timeout: 10_000 }, async t => {
  const h = sessionHarness(t, { seconds: 0.3, goal: { id: 'goal-1', revision: 1 } })
  const launch = () => JSON.parse(fs.readFileSync(h.recordPath, 'utf8'))
  const outsider = agentFor(h.workspace, h.cancel, 'outsider')
  const second = sessionHarness(t, { repo: h.repo, stopPath: path.join(h.root, 'stopped-second') })
  h.handlers.get('goal/changed')({ agent: outsider, change: { operation: 'create',
    ref: { id: 'goal-x', revision: 1 } } })
  assert.deepEqual(launch(), h.launchFacts)
  const agent = agentFor(h.workspace, h.cancel, 'owner')
  await h.handlers.get('agent/pre-step')({ agent, turn: 1 }, async () => ({ kind: 'enter' }))
  assert.deepEqual(launch(), { ...h.launchFacts, session: 'owner', disposition: 'open',
    goal: { id: 'goal-1', revision: 1 } })
  assert.deepEqual(JSON.parse(fs.readFileSync(second.recordPath, 'utf8')), second.launchFacts)
  h.handlers.get('goal/changed')({ agent: outsider, change: { operation: 'edit',
    ref: { id: 'goal-x', revision: 2 } } })
  assert.deepEqual(launch().goal, { id: 'goal-1', revision: 1 })
  h.setGoal(undefined)
  h.handlers.get('goal/changed')({ agent, change: { operation: 'clear',
    ref: { id: 'goal-1', revision: 2 } } })
  assert.deepEqual(launch().goal, { id: 'goal-1', revision: 1 })
  const expired = sessionHarness(t, { seconds: 0.05 })
  await new Promise(resolve => setTimeout(resolve, 100))
  assert.deepEqual(JSON.parse(fs.readFileSync(expired.recordPath, 'utf8')),
    { ...expired.launchFacts, disposition: 'expired' })
  await new Promise(resolve => setTimeout(resolve, 350))
  assert.equal(launch().disposition, 'expired')
  h.setGoal({ id: 'goal-resumed', revision: 1 })
  h.handlers.get('goal/changed')({ agent, change: { operation: 'resume',
    ref: { id: 'goal-resumed', revision: 1 } } })
  assert.equal(launch().disposition, 'expired')
  assert.deepEqual(launch().goal, { id: 'goal-1', revision: 1 })
})
