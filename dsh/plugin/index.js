/** EU4 scientific integration for one bounded native DSH session. */
import { createSession } from './session.js'
import { mountTools } from './tools.js'

export const name = 'eu4'
export const inject = ['tools', 'goals', 'agents', 'sessions']

export function apply(ctx, config) {
  const { python, infra, validator, validatorCommit, evidenceRoot,
    qualifierEnvironment, native } = config ?? {}
  const bindings = [python, infra, validator, validatorCommit, evidenceRoot,
    native?.workspace, native?.branch, native?.gitDir, native?.head, native?.deadline]
  if (!bindings.every(value => typeof value === 'string' && value.length > 0)
      || typeof qualifierEnvironment !== 'object' || qualifierEnvironment === null) {
    throw new Error('the EU4 plugin requires the launcher-bound session configuration')
  }
  const session = createSession(ctx, native)
  mountTools(ctx, { python, infra, validator,
    roots: { candidate: native.workspace, integration: infra, validator },
    validatorCommit, evidenceRoot, qualifierEnvironment, session,
    live: config?.live ?? null })
  return session
}
