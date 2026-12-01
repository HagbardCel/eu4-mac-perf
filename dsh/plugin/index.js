/** EU4 scientific integration for one bounded native DSH session.
 *
 * DSH owns the model, goals, continuation, sessions and standard tools. This
 * plugin adds only the scientific tools, the session deadline and the Git
 * checkpoint. Scientific implementations stay in the repository's Python
 * modules.
 */
import { createSession } from './session.js'
import { mountTools } from './tools.js'

export const name = 'eu4'
export const inject = ['tools', 'goals', 'agents', 'sessions']

export function apply(ctx, config) {
  const { python, infra, validator, validatorCommit, native } = config ?? {}
  const bindings = [python, infra, validator, validatorCommit, native?.workspace,
    native?.branch, native?.gitDir, native?.deadline, process.env.EU4_EVIDENCE_ROOT]
  if (!bindings.every(value => typeof value === 'string' && value.length > 0)) {
    throw new Error('the EU4 plugin requires the launcher-bound session configuration')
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
