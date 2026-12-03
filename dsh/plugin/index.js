/** EU4 scientific integration for one bounded native DSH session. */
import { createSession } from './session.js'
import { mountTools } from './tools.js'

export const name = 'eu4'
export const inject = ['tools', 'goals', 'agents', 'sessions']

export function apply(ctx, config) {
  const { python, infra, validator, validatorCommit, native } = config ?? {}
  const bindings = [python, infra, validator, validatorCommit, native?.workspace,
    native?.branch, native?.gitDir, native?.head, native?.deadline,
    process.env.EU4_EVIDENCE_ROOT, process.env.EU4_QUALIFY_PATH,
    process.env.EU4_QUALIFY_HOME, process.env.EU4_QUALIFY_TMPDIR]
  if (!bindings.every(value => typeof value === 'string' && value.length > 0)) {
    throw new Error('the EU4 plugin requires the launcher-bound session configuration')
  }
  for (const service of ['subprocess', 'sandbox', 'sandboxPolicy', 'jobs']) {
    if (!ctx.get(service)) throw new Error(`the EU4 plugin requires the ${service} service`)
  }
  const session = createSession(ctx, { ...native, python, infra, validator, validatorCommit })
  mountTools(ctx, {
    python,
    infra,
    workspace: native.workspace,
    validator,
    validatorCommit,
    session,
  })
  return session
}
