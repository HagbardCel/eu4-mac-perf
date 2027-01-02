/** The offline inner loop: one recorded discrepancy in one view directory.
 *
 * The agent gets file tools confined to the view, static research, inspection of
 * the recorded scenario, the trusted check and escalation. Which files exist and
 * which may be edited is the launcher's assignment; whether a change passes is
 * the checker's receipt. This plugin only closes admission.
 */
import { execFile } from 'node:child_process'
import { realpathSync, writeFileSync } from 'node:fs'
import { isAbsolute, join, relative, resolve, sep } from 'node:path'

export const name = 'eu4-inner'
export const inject = ['tools']

const FILE_TOOLS = { read: 'file_path', edit: 'file_path', write: 'file_path', grep: 'path', glob: 'path' }
const RESEARCH = ['resolve', 'search_text', 'function', 'decompile', 'callers', 'callees',
  'disassemble']
const VIEWS = ['issue', 'call', 'calls', 'object']
const OUTSIDE = 'paths must stay inside the assignment view'
const WRAPUP_STEPS = 3

/** Why a tool call is refused, or undefined. `view` is the resolved view path. */
export function violation(tool, args, { view, editable, own }) {
  if (own.includes(tool)) return undefined
  if (!Object.hasOwn(FILE_TOOLS, tool)) return `${tool} is not available in the inner loop`
  if (args?.sandbox_permissions && args.sandbox_permissions !== 'workspace-write') return OUTSIDE
  if (tool === 'glob' && typeof args?.pattern === 'string'
      && (isAbsolute(args.pattern) || args.pattern.split(/[\\/]/).includes('..'))) return OUTSIDE
  const raw = args?.[FILE_TOOLS[tool]]
  if (raw === undefined || raw === '') {
    return tool === 'grep' || tool === 'glob' ? undefined : 'file_path is required'
  }
  if (typeof raw !== 'string' || raw.startsWith('~') || raw.includes('\0')
      || raw.split(/[\\/]/).includes('..')) return OUTSIDE
  let target
  try { target = realpathSync(resolve(view, raw)) } catch {
    return 'no such file in the assignment view; glob lists what is available'
  }
  if (target !== view && !target.startsWith(view + sep)) return OUTSIDE
  if ((tool === 'edit' || tool === 'write') && !editable.includes(relative(view, target))) {
    return `only these files are editable: ${editable.join(', ')}`
  }
  return undefined
}

export function apply(ctx, config) {
  const { python, infra, assignment, directory, editable, deadline, researchCorpus,
    evidenceRoot } = config ?? {}
  if (![python, infra, assignment, directory, config?.view, researchCorpus, evidenceRoot]
    .every(value => typeof value === 'string' && value)
      || !Array.isArray(editable) || !Number.isFinite(deadline)) {
    throw new Error('the inner loop requires the launcher-bound assignment')
  }
  const view = realpathSync(config.view)
  let closed, checking = false, wrapup = 0
  const expired = () => Date.now() >= deadline * 1000

  const worker = (module, argv, signal) => new Promise((done, failed) => {
    execFile(python, ['-E', '-s', '-B', '-m', module, ...argv], {
      cwd: infra, maxBuffer: 4 * 1024 * 1024, signal, killSignal: 'SIGTERM',
      timeout: Math.max(1, Math.ceil(deadline * 1000 - Date.now())),
      env: { ...process.env, EU4_EVIDENCE_ROOT: evidenceRoot,
        EU4_RESEARCH_CORPUS: researchCorpus },
    }, (error, stdout, stderr) => {
      let value
      try { value = JSON.parse(stdout) } catch {
        return failed(new Error(`${module} failed: ${stderr.trim().slice(-500) || error?.message}`))
      }
      done(value)
    })
  })

  const record = (blocker, boundary, evidence) => writeFileSync(join(directory, 'escalation.json'),
    JSON.stringify({ blocker, boundary, evidence, time: new Date().toISOString() }, null, 2) + '\n')

  const definitions = [{
    name: 'eu4_research',
    description: 'Static analysis of the pinned original: resolve (symbol or 0x RVA), search_text, '
      + 'function, decompile, callers, callees, and disassemble (a function, or from an address, '
      + 'with the constants its operands load; offset and limit are bytes).',
    properties: { operation: { type: 'string', enum: RESEARCH }, target: { type: 'string' },
      offset: { type: 'integer' }, limit: { type: 'integer' } },
    required: ['operation', 'target'],
    execute: (args, signal) => worker('tools.research', [args.operation, args.target,
      ...(args.offset === undefined ? [] : ['--offset', String(args.offset)]),
      ...(args.limit === undefined ? [] : ['--limit', String(args.limit)])], signal),
  }, {
    name: 'eu4_inspect_scenario',
    description: 'Inspect the recorded original calls. view=call: one invocation with its '
      + 'recorded memory as little-endian 32-bit words, effects and resource values, shader '
      + 'sources included (bytes limits each preview). view=calls: a page of calls (offset, '
      + 'limit). view=object: every call passing or returning an address. view=issue: the issue '
      + 'as assigned, and the latest check. scenario selects 0, the active one, or an earlier '
      + 'passed regression.',
    properties: { view: { type: 'string', enum: VIEWS }, scenario: { type: 'integer' },
      offset: { type: 'integer' }, limit: { type: 'integer' }, invocation: { type: 'integer' },
      address: { type: 'string' }, bytes: { type: 'integer' } },
    required: ['view'],
    execute: (args, signal) => worker('tools.scenario_check',
      ['inspect', assignment, JSON.stringify(args)], signal),
  }, {
    name: 'eu4_check_scenario',
    description: 'Build the edited bodies and run the trusted check: native controls, the recorded '
      + 'scenario, then every previously passed scenario, and locate the first difference. It '
      + 'takes no options and each use counts against the check budget. A pass ends the assignment.',
    properties: {}, required: [],
    execute: async (_args, signal) => {
      checking = true
      try {
        const report = await worker('tools.scenario_check', ['check', assignment], signal)
        if (report.result === 'passed') closed = 'the check passed and editing is closed'
        if (report.result === 'refused') closed = report.detail
        if (report.result === 'blocked') {
          closed = 'the check cannot run'
          record(report.detail, 'trusted check', `check ${report.check}`)
        }
        return report
      } finally { checking = false }
    },
  }, {
    name: 'eu4_escalate',
    description: 'Stop and hand a blocker to the operator: missing evidence, a broken tool, a '
      + 'needed change outside the editable files, or a difference you cannot resolve.',
    properties: { blocker: { type: 'string' }, boundary: { type: 'string' },
      evidence: { type: 'string' } },
    required: ['blocker', 'boundary', 'evidence'],
    execute: async args => {
      record(args.blocker, args.boundary, args.evidence)
      closed = 'the assignment was escalated'
      return { recorded: true }
    },
  }]

  const own = definitions.map(definition => definition.name)
  for (const definition of definitions) {
    ctx.effect(() => ctx.tools.register({
      name: definition.name, description: definition.description,
      parameters: { type: 'object', properties: definition.properties,
        required: definition.required, additionalProperties: false },
      output: { schema: { type: 'object', additionalProperties: true },
        render: (_args, value) => [{ type: 'text', text: JSON.stringify(value) }] },
      execute: (args, exec) => definition.execute(args ?? {}, exec.signal),
    }))
  }
  ctx.effect(() => ctx.tools.guard(exec => {
    if (closed) return `${closed}; finish with a short report and call no more tools`
    if (expired()) return 'the assignment deadline has passed'
    if (checking) return 'wait for the running check'
    return violation(exec.name, exec.arguments, { view, editable, own })
  }))
  ctx.on('agent/pre-step', async (_step, next) => {
    if (expired() || (closed && ++wrapup > WRAPUP_STEPS)) return { kind: 'reject' }
    return next()
  })
}
