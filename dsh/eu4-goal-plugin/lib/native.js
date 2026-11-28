/** Checkpoint native turns and enforce one operator-owned session deadline. */
import { execFile } from 'node:child_process'
import { setTimeout as delay } from 'node:timers/promises'
import { promisify } from 'node:util'

const run = promisify(execFile)
const foregroundTools = new Set([
  'bash', 'read', 'edit', 'write', 'apply_patch', 'glob', 'grep', 'read_image', 'skill',
  'get_goal', 'create_goal', 'update_goal', 'eu4_re_query', 'eu4_research', 'eu4_case_inspect',
])
const checkpointScript = `
from pathlib import Path
import sys
from automation.candidate_snapshot import (
    checkpoint, NATIVE_SCIENTIFIC_PATHS, NATIVE_PROTECTED_PATHS, NATIVE_EXCLUDED_PATHS,
)
workspace, branch, identity = sys.argv[1:]
print(checkpoint(Path(workspace), Path.cwd(), branch, identity,
                 allowed=NATIVE_SCIENTIFIC_PATHS, forbidden=NATIVE_PROTECTED_PATHS,
                 excluded=NATIVE_EXCLUDED_PATHS))
`

export function nativeSession(ctx, config) {
  const { workspace, branch, deadline, infra, python } = config
  const remaining = Number(deadline) * 1000 - Date.now()
  const expires = performance.now() + remaining
  let owner
  let admitted
  let pending
  let writing
  let failure = !workspace || !branch || !Number.isFinite(remaining)
    ? new Error('native reconstruction requires a bound workspace and deadline')
    : undefined
  let stopped = false
  let shutdown
  let round
  const expired = () => stopped || performance.now() >= expires || Date.now() >= Number(deadline) * 1000
  const owns = (agent) => agent && agent.session === owner?.session
  const activeJobs = () => ctx.get('jobs')?.list(owner.session.id).filter(job => job.finishedAt === undefined) ?? []

  // A job result records the shell's exit. Only DSH's subprocess handle
  // confirms that its observable process group has exited.
  ctx.effect(() => {
    const runtime = ctx.get('subprocess')
    if (!runtime) {
      failure = new Error('native subprocess service is unavailable')
      return
    }
    const spawn = runtime.spawn
    runtime.spawn = function (spec) {
      const current = round
      if (!current) return spawn.call(this, spec)
      const signal = spec.signal ? AbortSignal.any([spec.signal, current.stop.signal]) : current.stop.signal
      const handle = spawn.call(this, { ...spec, signal })
      const exited = handle.waitForExit().catch(() => false)
      current.exited = Promise.all([current.exited, exited]).then(([prior, next]) => prior && next)
      return handle
    }
    return () => { runtime.spawn = spawn }
  })

  async function settleWriters() {
    round?.stop.abort()
    const jobs = activeJobs()
    const registry = ctx.get('jobs')
    for (const job of jobs) registry.kill(job.id, owner.session.id)
    await Promise.all(jobs.map(job => registry.wait(job.id, 15_000, owner.session.id)))
    if (activeJobs().length) throw new Error('native jobs did not confirm shutdown')
    if (round && !await Promise.race([round.exited, delay(15_000, false, { ref: false })])) {
      throw new Error('native shell processes did not confirm shutdown')
    }
  }

  async function flush(session) {
    if (session !== owner?.session || pending === undefined) return
    if (failure) throw failure
    if (writing) return writing
    const turn = pending
    writing = (async () => {
      await shutdown
      await settleWriters()
      if (ctx.get('terminals')?.list(owner).length) {
        throw new Error('cannot checkpoint while native terminals remain active')
      }
      const { stdout } = await run(python, ['-I', '-c',
        'import sys; sys.path.insert(0, sys.argv.pop(1)); ' + checkpointScript.trim(),
        infra, workspace, branch, `${session.id}:${turn}`], { cwd: infra, timeout: 120_000,
        env: { PATH: '/usr/bin:/bin', LC_ALL: 'C' } })
      pending = undefined
      round = undefined
      ctx.logger.info(`candidate checkpoint ${stdout.trim()}`)
    })().catch(error => { failure = error; throw error }).finally(() => { writing = undefined })
    return writing
  }

  function stop(cancelTurn) {
    if (stopped) return shutdown
    stopped = true
    if (!owner) return
    shutdown = Promise.resolve().then(async () => {
      ctx.goals.disarm(owner)
      if (cancelTurn) owner.cancel({ kind: 'user' })
      await settleWriters()
    })
    return shutdown
  }

  ctx.effect(() => {
    const timer = setTimeout(async () => {
      try {
        await stop(true)
        if (owner?.status === 'idle') await ctx.sessions.flush(owner.session)
      } catch (error) { ctx.logger.error(error) }
    }, Number.isFinite(remaining) ? Math.max(0, remaining) : 0)
    return () => clearTimeout(timer)
  })
  ctx.on('session/flush', flush)
  ctx.on('goal/changed', ({ agent, change }) => {
    if (agent.session.header.cwd === workspace && (!owner || owns(agent)) &&
        change.operation === 'pause' && ctx.agents.currentInitiator() !== agent) {
      stop(true)?.catch(error => ctx.logger.error(error))
    }
  })
  ctx.on('eu4/worker-unsettled', session => {
    if (session !== owner?.session) return
    failure = new Error('native tool worker did not confirm shutdown')
    stop(true)?.catch(error => ctx.logger.error(error))
    ctx.logger.error(failure)
  })
  ctx.on('session/event', (session, event) => {
    if (event.type !== 'turn/end' || session.header.cwd !== workspace ||
        (owner && session !== owner.session)) return
    if (event.data.turn === admitted) {
      pending = admitted
      admitted = undefined
    }
    if (event.data.reason.kind === 'aborted' &&
        (owner || event.data.reason.reason?.kind === 'user')) {
      stop(false)?.catch(error => ctx.logger.error(error))
    }
  })
  ctx.on('agent/status', ({ agent, status }) => {
    if (status === 'idle' && owns(agent) && pending !== undefined) {
      void ctx.sessions.flush(agent.session).catch(error => ctx.logger.error(error))
    }
  })
  ctx.on('agent/pre-step', async ({ agent, turn }, next) => {
    if (expired() || failure || agent.session.header.cwd !== workspace ||
        (owner && !owns(agent))) return { kind: 'reject' }
    if (!owner && agent.session.snapshotEvents().some(event => event.type === 'user/message')) {
      return { kind: 'reject' }
    }
    owner ??= agent
    try {
      if (pending !== undefined) await ctx.sessions.flush(agent.session)
    } catch { return { kind: 'reject' } }
    if (expired()) return { kind: 'reject' }
    const decision = await next()
    if (expired() || failure) return { kind: 'reject' }
    if (decision.kind === 'enter' && admitted !== turn) {
      round = { stop: new AbortController(), exited: Promise.resolve(true) }
      admitted = turn
    }
    return decision
  })
  ctx.effect(() => ctx.tools.guard(exec => {
    if (!owns(exec.agent) || admitted === undefined || expired() || pending !== undefined || writing || failure) {
      return 'native reconstruction admission is closed'
    }
    const policy = ctx.get('sandboxPolicy')?.resolve({ session: exec.agent.session })
    if (policy?.mode !== 'workspace-write' || policy.workspaceRoot !== workspace ||
        policy.additionalWritableRoots?.length) return 'native reconstruction requires confined workspace writes'
    const args = exec.arguments ?? {}
    if (exec.name === 'eu4_replay' && ['qualify', 'verify'].includes(args.op)) return
    if (exec.name === 'eu4_diff_inspect' && !args.build_case && !args.temporal_artifacts) return
    if (!foregroundTools.has(exec.name) || args.run_in_background ||
        (args.sandbox_permissions && args.sandbox_permissions !== 'workspace-write')) {
      return 'use confined foreground tools for offline diagnostics'
    }
  }))
}
