import { execFileSync } from 'node:child_process'
import { isAbsolute } from 'node:path'

export const name = 'eu4-tools'
export const inject = ['tools', 'subprocess', 'sandbox', 'sandboxPolicy']

const pythonEntry = 'import sys; sys.path.insert(0, sys.argv.pop(1)); ' +
  'from automation.agent_tools import main; raise SystemExit(main())'

const environment = new Set([
  'PATH', 'HOME', 'TMPDIR', 'LANG', 'LC_ALL', 'TERM', 'JAVA_HOME', 'GHIDRA_INSTALL',
  'EU4_RE_EXPORT', 'EU4_RE_INDEX', 'EU4_RE_REVISION', 'EU4_EVIDENCE_ROOT',
  'EU4_GFX_SESSION_ROOT', 'EU4_LAUNCH_LEASE_DIR', 'EU4_TEST_PROFILE',
  'EU4_OFFLINE_ONLY', 'EU4_NATIVE_SESSION', 'EU4_DSH_PYTHON',
])

export function apply(ctx, { python, infra, nativeWorkspace }) {
  if (![python, infra, nativeWorkspace].every(value => value && isAbsolute(value))) {
    throw new Error('scientific tools require the interpreter, infrastructure and worktree from run.sh')
  }
  const base = [python, '-I', '-B', '-c', pythonEntry, infra]
  const catalog = JSON.parse(execFileSync(python, [...base.slice(1), 'describe'], {
    cwd: infra, encoding: 'utf8', timeout: 15_000,
  }))
  for (const definition of catalog) {
    ctx.effect(() => ctx.tools.register({
      ...definition,
      output: {
        schema: { type: 'object', additionalProperties: true },
        render: (_args, value) => [{ type: 'text', text: JSON.stringify(value) }],
      },
      async execute(args, exec) {
        const session = exec.agent.session
        if (session.header.cwd !== nativeWorkspace) throw new Error('scientific tool worktree differs')
        const signal = AbortSignal.any([
          ...(exec.signal ? [exec.signal] : []), AbortSignal.timeout(900_000),
        ])
        signal.throwIfAborted()
        const source = definition.name === 'eu4_replay' ? nativeWorkspace : infra
        let argv = [...base.slice(0, -1), source, 'invoke', definition.name, JSON.stringify(args ?? {})]
        const qualify = definition.name === 'eu4_qualify'
        const keep = new Set(environment)
        if (qualify) {
          argv.push(nativeWorkspace)
          keep.add('EU4_QUALIFICATION_POLICY')
          keep.add('EU4_QUALIFICATION_POLICY_SHA256')
        } else {
          const policy = ctx.get('sandboxPolicy').resolve({ session })
          if (policy.mode !== 'workspace-write' || policy.workspaceRoot !== nativeWorkspace ||
              policy.additionalWritableRoots?.length) throw new Error('scientific tools require confined workspace writes')
          argv = (await ctx.get('sandbox').confine(argv, policy, signal)).argv
        }
        const env = Object.fromEntries(Object.entries(process.env).map(
          ([key, value]) => [key, keep.has(key) ? value : undefined],
        ))
        signal.throwIfAborted()
        const worker = ctx.get('subprocess').spawn({
          argv, cwd: qualify ? infra : nativeWorkspace, env, signal, graceMs: 12_000,
          stdio: { stdin: 'ignore', stdout: { maxBytes: 512_000 }, stderr: { maxBytes: 8000 } },
        })
        const outcome = await worker.done
        signal.throwIfAborted()
        const stdout = worker.collected.stdout.readFrom(0)
        const stderr = worker.collected.stderr.readFrom(0).text
        if (stdout.lossy) throw new Error('scientific tool output exceeded its response limit; inspect the full report on disk')
        try {
          return JSON.parse(stdout.text)
        } catch {
          throw new Error(`scientific tool produced no JSON (exit ${outcome.exitCode}): ${stderr.trim()}`)
        }
      },
    }))
  }
  ctx.logger.info(`Mounted ${catalog.length} scientific tools with ${python}`)
}
