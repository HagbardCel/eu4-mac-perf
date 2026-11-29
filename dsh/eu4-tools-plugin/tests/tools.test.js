import assert from 'node:assert/strict'
import { execFileSync, spawnSync } from 'node:child_process'
import { mkdtempSync, realpathSync, rmSync, writeFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join, resolve } from 'node:path'
import test from 'node:test'
import { fileURLToPath } from 'node:url'

import { apply } from '../lib/index.js'

const infra = fileURLToPath(new URL('../../../', import.meta.url)).replace(/\/$/, '')
const python = execFileSync(process.env.EU4_DSH_PYTHON || 'python3', [
  '-c', 'import sys; print(sys.executable)',
], { encoding: 'utf8' }).trim()

process.env.EU4_DSH_PYTHON = python

function mount(workspace) {
  const mounted = new Map()
  const spawned = []
  const services = {
    sandboxPolicy: {
      resolve: () => ({ mode: 'workspace-write', workspaceRoot: workspace }),
    },
    sandbox: { confine: async argv => ({ argv }) },
    subprocess: {
      spawn(spec) {
        spawned.push(spec)
        const [command, ...args] = spec.argv
        const result = spawnSync(command, args, { cwd: spec.cwd, env: spec.env, encoding: 'utf8' })
        if (result.error) throw result.error
        const stream = text => ({ readFrom: () => ({ text }) })
        return { done: Promise.resolve({ exitCode: result.status }),
          collected: { stdout: stream(result.stdout), stderr: stream(result.stderr) } }
      },
    },
  }
  apply({
    effect: fn => fn(), tools: { register: value => mounted.set(value.name, value) },
    get: service => services[service], logger: { info() {} },
  }, { python, infra, nativeWorkspace: workspace })
  return { mounted, spawned, exec: { agent: { session: { header: { cwd: workspace } } } } }
}

test('native discovery uses the CLI contract and forwards the complete Python result', async () => {
  const workspace = mkdtempSync(join(tmpdir(), 'eu4-native-tools-'))
  try {
    const { mounted, spawned, exec } = mount(workspace)
    const catalog = JSON.parse(execFileSync(python, ['-m', 'automation.agent_tools', 'describe'],
      { cwd: infra, encoding: 'utf8' }))
    assert.equal(mounted.size, 8)
    assert.deepEqual([...mounted.keys()], catalog.map(definition => definition.name))
    assert(!mounted.get('eu4_session').parameters.properties.op.enum.includes('terminate'))
    assert(!mounted.get('eu4_replay').parameters.properties.op.enum.includes('qualify'))
    const tool = mounted.get('eu4_session')
    const value = await tool.execute({ op: 'discover', evidence_root: workspace, limit: 2 }, exec)
    const direct = JSON.parse(execFileSync(python, ['-m', 'automation.agent_tools', 'eu4_session',
      'discover', '--evidence-root', workspace, '--limit', '2'],
    { cwd: infra, encoding: 'utf8', env: { ...process.env, EU4_DSH_PYTHON: python } }))
    assert.deepEqual(value, direct)
    assert.equal(spawned[0].cwd, workspace)
    const invalid = await tool.execute({ op: 'discover', limit: 'bad' }, exec)
    assert.equal(invalid.status, 'error')
    assert.match(invalid.reason, /invalid limit/)
    const capture = mounted.get('eu4_capture')
    assert.deepEqual(capture.parameters.properties.op.enum,
      ['health', 'frames', 'graph', 'gl-control', 'gl-control-compare'])
    const health = await capture.execute({ op: 'health', run: workspace }, exec)
    const cli = JSON.parse(execFileSync(python, ['-m', 'automation.agent_tools',
      'eu4_capture', 'health', '--run', workspace], { cwd: infra, encoding: 'utf8' }))
    assert.deepEqual(health, cli)
  } finally {
    rmSync(workspace, { recursive: true, force: true })
  }
})

test('qualifier binds the workspace at invocation and rejects other sessions', async () => {
  const { mounted, spawned, exec } = mount(infra)
  const tool = mounted.get('eu4_qualify')
  assert.equal(tool.parameters.properties.workspace, undefined)
  await assert.rejects(tool.execute({ commit: 'bad' }, {
    agent: { session: { header: { cwd: resolve(infra, '..') } } },
  }), /worktree differs/)
  assert.equal(spawned.length, 0)
  const result = await tool.execute({ commit: 'bad' }, exec)
  assert.equal(result.status, 'refused')
  assert.match(result.reason, /full candidate commit/)
  assert.equal(spawned[0].argv.at(-1), infra)
})


test('native diagnostics preserve the compact scientific outcome from Python', async () => {
  const workspace = realpathSync(mkdtempSync(join(tmpdir(), 'eu4-native-diagnosis-')))
  try {
    const { mounted, exec } = mount(workspace)
    const tool = mounted.get('eu4_diff_inspect')
    const locator = join(workspace, 'diagnostic-report.json')
    const first = { event: 17, resource: 'tex:433', kind: 'intermediate', confidence: 'high' }
    for (const [classification, diagnostic] of [
      ['qualified_difference', 'complete'],
      ['difference_with_partial_state_coverage', 'partial'],
    ]) {
      writeFileSync(locator, JSON.stringify({
        classification, first_divergence: { ...first, detail: 'é'.repeat(9000) },
      }))
      const native = await tool.execute({ run: workspace }, exec)
      const direct = JSON.parse(execFileSync(python, ['-m', 'automation.agent_tools',
        'eu4_diff_inspect', '--run', workspace], { cwd: infra, encoding: 'utf8' }))
      assert.deepEqual(native, direct)
      assert.deepEqual(native.outcome, { verdict: 'different', diagnostic, evidence: 'valid' })
      assert.deepEqual(native.result.first_divergence, first)
      assert.equal(native.result.report, locator)
      assert.equal(native.result.details_omitted, true)
      assert(Buffer.byteLength(JSON.stringify(native)) < 8192)
    }
  } finally {
    rmSync(workspace, { recursive: true, force: true })
  }
})
