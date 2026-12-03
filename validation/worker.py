"""Native worker boundary for independent qualification.

One Seatbelt profile per execution: an explicit readable input, a fresh
writable output directory, Apple's graphics and compiler services, bounded
runtime, and unconditional process-group cleanup.

This establishes practical independence, not protection against arbitrary
malicious code: the trusted observer and the candidate backend share an address
space. That limitation is documented rather than overstated.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
import signal
import subprocess
import time

RESOURCE_FENCES = [
    '(allow process-exec-interpreter (literal "/usr/lib/dyld"))',
    '(allow file-read* file-map-executable (subpath "/System/Library") '
    '(subpath "/usr/lib") (subpath "/usr/share") (literal "/dev/null"))',
    '(allow file-write-data (literal "/dev/null"))',
]


def profile(readable: tuple[Path, ...], writable: Path, *,
            executables: tuple[Path, ...], graphics: str, translated: bool,
            tools: bool = False, interpreted: bool = False) -> str:
    entries = [
        "(version 3)",
        "(deny default)",
        '(import "dyld-support.sb")',
        "(allow syscall* process-info* sysctl-read file-read-metadata file-test-existence)",
        '(allow system-mac-syscall (mac-policy-name "AMFI"))',
        *RESOURCE_FENCES,
        *(f"(allow process-exec* file-read* file-map-executable "
          f"(literal {json.dumps(path)}))"
          for executable in executables
          for path in dict.fromkeys((str(executable), str(Path(executable).resolve())))),
        f"(allow file-write* (subpath {json.dumps(str(writable))}))",
    ]
    for path in (writable, *readable):
        rule = "subpath" if path.is_dir() else "literal"
        entries.append(
            f"(allow file-read* file-map-executable ({rule} {json.dumps(str(path))}))")
    if tools:
        entries.append("(allow process-fork)")
    if interpreted:
        # CPython performs descriptor control through fcntl during startup.
        entries.append("(allow system-fcntl)")
    if translated:
        entries.extend([
            '(allow system-fcntl (fcntl-command 104))',  # Rosetta AOT signatures.
            "(allow dynamic-code-generation)",
            '(allow file-read* file-map-executable (subpath "/private/var/db/oah") '
            '(literal "/Library/Apple/usr/libexec/oah/libRosettaRuntime"))',
            '(allow mach-lookup (global-name "com.apple.oahd"))',
        ])
    if graphics in ("gl", "metal"):
        entries.extend([
            '(import "system.sb")',
            "(system-graphics)",
            "(allow iokit-get-properties)",
            '(allow iokit-open-service (iokit-registry-entry-class-prefix "AGXAcceleratorG"))',
            '(allow iokit-open-user-client (iokit-user-client-class "AGXDevice" '
            '"AGXGLContext" "AGXDeviceUserClient" "AGXCommandQueue" "AGXSharedUserClient" '
            '"IOGPUDeviceUserClient" "IOSurfaceRootUserClient" "AGPMClient"))',
            '(allow mach-lookup (global-name "com.apple.windowserver.active" '
            '"com.apple.MTLCompilerService"))',
        ])
    if graphics == "metal":
        cache = Path(os.confstr(65538)).resolve(strict=True)  # user cache directory
        compiler_cache = " ".join(
            f"(subpath {json.dumps(str(cache / name))})"
            for name in ("com.apple.metalfe", "com.apple.gpuarchiver"))
        # Delegate only Apple's own compiler caches to the system compiler.
        entries.extend([
            '(allow system-mac-syscall (require-all (mac-policy-name "Sandbox") '
            '(mac-syscall-number 5)))',
            '(allow file-issue-extension (require-all '
            '(extension-class "com.apple.app-sandbox.read" "com.apple.app-sandbox.read-write") '
            f'(require-any (subpath {json.dumps(str(writable))}) {compiler_cache})))',
        ])
    return "\n".join(entries)


def run(command, *, writable: Path, readable=(), graphics: str | None = None,
        translated: bool = False, tools: bool = False, timeout: float = 120,
        executables: tuple[Path, ...] = (), environment: dict | None = None,
        interpreted: bool = False,
        stdin_text: str | None = None) -> subprocess.CompletedProcess:
    """Supervise one confined execution and always clean up its process group."""
    command = [str(argument) for argument in command]
    program = Path(command[0])
    if not program.is_absolute():
        raise ValueError("worker executable must be absolute")
    writable = writable.resolve(strict=True)
    readable = tuple(Path(path).resolve(strict=True) for path in readable)
    child_environment = {
        "PATH": "/usr/bin:/bin",
        "LC_ALL": "C",
        "HOME": str(writable),
        "TMPDIR": str(writable) + "/",
        "EU4_QUALIFICATION_WORKER": "1",
        "PYTHONDONTWRITEBYTECODE": "1",
    }
    child_environment.update(environment or {})
    admitted = tuple(dict.fromkeys((program, *executables)))
    policy = profile(readable, writable, executables=admitted,
                     graphics=graphics or "none", translated=translated,
                     tools=tools, interpreted=interpreted)
    with subprocess.Popen(
            ["/usr/bin/sandbox-exec", "-p", policy, *command],
            cwd=writable, env=child_environment,
            stdin=subprocess.PIPE if stdin_text is not None else subprocess.DEVNULL,
            stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            start_new_session=True, text=True) as child:
        try:
            stdout, stderr = child.communicate(input=stdin_text, timeout=timeout)
        except subprocess.TimeoutExpired as expired:
            os.killpg(child.pid, signal.SIGKILL)
            child.wait()
            raise TimeoutError(f"qualification worker exceeded {timeout}s") from expired
        finally:
            try:
                os.killpg(child.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
        return subprocess.CompletedProcess(command, child.returncode, stdout, stderr)


def compile(command, *, readable=(), writable: Path, timeout: float = 240,
            linker: Path | None = None) -> subprocess.CompletedProcess:
    """Run one trusted compiler invocation inside the same fence.

    A candidate source file can include or assemble external content, so the
    compiler runs with the candidate sources, the SDK, the toolchain resources
    and the build directory as its only visible inputs.
    """
    return run(command, writable=writable, readable=readable, tools=True,
               timeout=timeout,
               executables=() if linker is None else (linker,))
