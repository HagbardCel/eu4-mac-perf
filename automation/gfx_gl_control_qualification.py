"""Independent selected-draw execution and diagnostic BGRA comparison.

The trusted revision qualifier selects the candidate and restricted inputs.
The native worker receives pre-draw inputs, never the post-draw reference.
The trusted observer records restoration, actual submission and the paired
draw omission. Standalone image comparison makes no provenance decision.
"""

from __future__ import annotations

import hashlib
import json
import subprocess
from pathlib import Path

from automation import gfx_gl_replay_input as replay_input
from automation import gfx_frame_pixels
from automation.gfx_artifacts import sha256_file as _sha

COMPARISON_SCHEMA = "gfx-gl-control-comparison/v1"
DEFAULT_RESOURCE = "fb:0"


class QualificationError(RuntimeError):
    def __init__(self, kind: str, detail: str = ""):
        super().__init__(kind if not detail else f"{kind}: {detail}")
        self.kind = kind
        self.detail = detail


def _reference_pixels(path: Path, digest: str, width: int, height: int) -> bytes:
    payload = path.read_bytes()
    if hashlib.sha256(payload).hexdigest() != digest:
        raise QualificationError("reference_identity", "reference image changed after authentication")
    expected = width * height * 4
    if width <= 0 or height <= 0 or len(payload) != expected:
        raise QualificationError("reference_extent", f"reference image has {len(payload)} bytes, expected {expected}")
    return payload


def compare_payloads(live: bytes, control: bytes, width: int, height: int,
                     *, live_path: Path | None = None,
                     control_path: Path | None = None) -> dict:
    """Compare already-loaded BGRA payloads without re-reading a path."""
    if width <= 0 or height <= 0:
        raise QualificationError("invalid_extent", f"{width}x{height}")
    expected = width * height * 4
    if len(live) != expected or len(control) != expected:
        raise QualificationError(
            "invalid_payload",
            f"expected {expected} BGRA bytes, live={len(live)} "
            f"control={len(control)}")
    statistics = gfx_frame_pixels.compare_images(live, control, width, height)
    exact, _ = gfx_frame_pixels.exact_comparison_statistics(statistics, width, height)
    return {
        "schema": COMPARISON_SCHEMA,
        "status": "exact" if exact else "different",
        "exact": exact,
        "width": width,
        "height": height,
        "live": {"path": str(live_path or ""),
                 "sha256": hashlib.sha256(live).hexdigest()},
        "control": {"path": str(control_path or ""),
                    "sha256": hashlib.sha256(control).hexdigest()},
        "statistics": statistics,
    }


def compare(live_path: Path | str, control_path: Path | str,
            width: int, height: int) -> dict:
    """Compare two BGRA images exactly; no provenance decision is made here."""
    live_path = Path(live_path)
    control_path = Path(control_path)
    try:
        live = live_path.read_bytes()
    except OSError as exc:
        raise QualificationError("unreadable_live", f"{live_path}: {exc}") from exc
    try:
        control = control_path.read_bytes()
    except OSError as exc:
        raise QualificationError(
            "unreadable_control", f"{control_path}: {exc}") from exc
    return compare_payloads(
        live, control, width, height, live_path=live_path,
        control_path=control_path)


def _event(events: list[dict], index: int) -> dict | None:
    return next(
        (event for event in events
         if type(event.get("index")) is int and event.get("index") == index),
        None)


def _verified_input_package(path: Path, expected: str) -> dict:
    package = replay_input.verify_package(path)
    if package["package_sha256"] != expected:
        raise QualificationError("package_identity", "restricted replay inputs changed")
    return package


def preflight_reference(frame_dir: Path, trace: dict, seal: dict, trusted: dict,
                        selection: dict) -> dict:
    """Classify original evidence before a renderer is built or executed."""
    from automation import gfx_frame_graph, gfx_observation

    if gfx_observation.authority(trace, seal) not in ("authentic", "synthetic"):
        return {"verdict": "invalid_provenance", "problems": ["reference has no verified execution tier"]}
    events = trace["_events"]
    draw_id = selection.get("draw")
    resource = selection.get("resource")
    workload = selection.get("workload")
    if workload is not None:
        matches = []
        for event in events:
            draw = event.get("draw") or {}
            color = (event.get("target") or {}).get("color_attachment") or {}
            shaders = (event.get("program") or {}).get("shaders") or []
            if (event.get("kind") == "draw"
                    and draw.get("caller_rva") == workload["caller_rva"]
                    and len(shaders) == len(workload["shader_sha256"])
                    and {row["stage"]: row["sha256"] for row in shaders}
                    == workload["shader_sha256"]
                    and all(color.get(key) == value for key, value in
                            workload["color_attachment"].items())):
                matches.append(event)
        if len(matches) != 1:
            return {"verdict": "inapplicable_reference",
                    "problems": ["semantic workload does not identify a unique original draw"]}
        selected = matches[0]
        if draw_id is not None and selected.get("index") != draw_id:
            return {"verdict": "invalid_provenance",
                    "problems": ["selected event disagrees with the workload identity"]}
        draw_id = selected.get("index")
        resource = resource or f"tex:{selected['target']['color_attachment']['name']}"
    draw = _event(events, draw_id)
    if not draw or draw.get("kind") != "draw":
        return {"verdict": "invalid_provenance", "problems": ["selected draw is absent"]}
    checkpoint_id = selection.get("checkpoint", draw_id)
    scope = {"draw": draw_id, "resource": resource, "checkpoint": checkpoint_id}
    if resource == DEFAULT_RESOURCE:
        facts = replay_input.derive_evidence(
            trace, seal, draw_event=draw_id, checkpoint_event=checkpoint_id,
            resource=resource, width=seal["width"], height=seal["height"])
        missing = list(facts.get("missing") or [])
        unsupported = list(facts.get("unsupported") or [])
        if (facts.get("drawable") or {}).get("depth_bits") == 32:
            missing.append("lossless original D32 depth observation")
        if not missing and not unsupported:
            unsupported.append("selected-draw candidate scope requires a color-only offscreen target")
        verdict = ("missing_original_observation" if missing else
                   "inapplicable_reference" if unsupported else "eligible")
        return {"verdict": verdict, "scope": scope, "problems": missing + unsupported}

    graph = gfx_frame_graph.build(frame_dir, trace, trusted_evidence=trusted)
    target = draw.get("target") or {}
    attachment = target.get("color_attachment") or {}
    if (resource != f"tex:{attachment.get('name')}" or attachment.get("type") != "texture"
            or attachment.get("level") != 0 or attachment.get("internal_format") != "RGBA8"):
        return {"verdict": "unsupported_execution_scope", "scope": scope,
                "problems": ["selected target is outside the color-only RGBA8 level-0 scope"]}
    if graph.get("status") == "invalid":
        return {"verdict": "invalid_provenance", "scope": scope,
                "problems": graph.get("reasons") or ["sealed graph is invalid"]}
    producers = (graph.get("resources", {}).get(resource) or {}).get("producers") or []
    earlier = [item for item in producers if item["event"] < draw_id]
    missing = []
    clear = None
    clear_event = None
    if earlier and (earlier[-1].get("coverage") or {}).get("color_full"):
        clear_event = _event(events, earlier[-1]["event"])
        if clear_event is not None and clear_event.get("kind") == "clear":
            clear = clear_event.get("color")
    missing.extend(replay_input._state_problems(draw_id, draw.get("state") or {}))
    direct = next((row for row in (graph.get("prefix") or {}).get("post_events") or []
                   if row.get("event") == draw_id and row.get("resource") == resource), None)
    if direct is None:
        history = gfx_frame_graph.load_frame_history(frame_dir, trace)
        if history.get("status") == "invalid":
            return {"verdict": "invalid_provenance", "scope": scope,
                    "problems": history.get("reasons") or ["invalid texture history"]}
        reads = ([_event(events, checkpoint_id) or {}] if "checkpoint" in selection else
                 [event for event in events
                  if type(event.get("index")) is int and event["index"] > draw_id])
        fetched = [
            (read["index"], level) for read in reads for texture in read.get("textures") or []
            if texture.get("name") == attachment["name"]
            for level in texture.get("levels") or [] if level.get("level") == 0]
        if len(fetched) != 1:
            missing.append("unique later readback of the selected original subresource")
        elif history.get("status") != "verified":
            scope["later_readback"] = fetched[0][0]
            missing.append("sealed texture lifecycle between production and later readback")
        else:
            scope["later_readback"] = fetched[0][0]
            name = str(attachment["name"])
            changes = [*history.get("delete_events", {}).get(name, []),
                       *history.get("mutation_events", {}).get(name, []),
                       *(producer["event"] for producer in producers)]
            if any(draw_id < event <= fetched[0][0] for event in changes):
                missing.append("later readback crosses an attachment write or lifetime change")
            # A later sampled texture inventory lacks an authenticated
            # immediate observation and freshness witness for this contract.
            missing.append("authenticated freshness and lifetime of the later readback")
        missing.append("direct original attachment observation including depth/stencil applicability")
    else:
        semantics = draw.get("draw") or {}
        submission = draw.get("submission") or {}
        required_submission = {
            "api": "glDrawArrays", "target_continuity": "entry_submission_exit",
            "call_id": semantics.get("call_id"),
            "framebuffer": target["framebuffer"], "read_framebuffer": target["framebuffer"],
            "attachment": attachment["name"], "level": 0, "samples": 0,
            "draw_buffer": 0x8ce0, "read_buffer": 0x8ce0,
            "depth_present": False, "stencil_present": False,
            **{key: semantics.get(key) for key in ("mode", "first", "count")},
        }
        if (semantics.get("indexed") is not False or semantics.get("instance_count") != 1
                or semantics.get("base_vertex") != 0
                or semantics.get("mode") not in (4, 5)
                or type(semantics.get("first")) is not int or semantics["first"] < 0
                or type(semantics.get("count")) is not int or semantics["count"] < 3):
            missing.append("supported nonindexed glDrawArrays semantics")
        if (type(submission.get("call_id")) is not int or submission["call_id"] <= 0
                or any(submission.get(key) != value for key, value in required_submission.items())):
            missing.append("effective GL submission and entry-to-exit attachment continuity")
        program = draw.get("program") or {}
        linkage = draw.get("program_diagnostics") or {}
        shaders = program.get("shaders") or []
        if (linkage.get("link") is not True
                or len(shaders) != 2
                or {shader.get("stage") for shader in shaders} != {"vertex", "pixel"}
                or any(shader.get("compile") is not True for shader in shaders)
                or linkage.get("active_attributes") != len(draw.get("attributes") or [])
                or linkage.get("active_uniforms") != len(program.get("uniforms") or [])):
            missing.append("effective linked shader and complete active program inputs")
        observed_target = direct.get("target") or {}
        observed_attachment = observed_target.get("color_attachment") or {}
        if (observed_target.get("framebuffer") != target.get("framebuffer")
                or any(observed_attachment.get(key) != attachment.get(key)
                       for key in ("name", "level", "type", "internal_format"))):
            return {"verdict": "invalid_provenance", "scope": scope,
                    "problems": ["post-draw attachment identity differs from the selected draw"]}
        if any(texture.get("name") == attachment["name"]
               for texture in draw.get("textures") or []):
            missing.append("draw samples its own color attachment")
        pre = draw.get("pre_image") or {}
        initial_color = None
        if pre:
            initial_identity = {"framebuffer": target["framebuffer"], "attachment": attachment["name"],
                                "level": attachment["level"], "width": attachment["width"],
                                "height": attachment["height"], "origin": "lower_left",
                                "internal_format": 0x8058, "pixel_format": "BGRA8"}
            name = pre.get("file")
            if (not isinstance(name, str) or Path(name).name != name
                    or any(pre.get(key) != value for key, value in initial_identity.items())):
                return {"verdict": "invalid_provenance", "scope": scope,
                        "problems": ["direct pre-draw attachment identity differs"]}
            seed_path = frame_dir / "blobs" / name
            if (_sha(seed_path) != pre.get("sha256")
                    or seed_path.stat().st_size != attachment["width"] * attachment["height"] * 4):
                return {"verdict": "invalid_provenance", "scope": scope,
                        "problems": ["direct pre-draw attachment payload differs"]}
            initial_color = {**pre, "source": "direct_pre_draw", "event": draw_id}
        elif isinstance(clear, list) and len(clear) == 4 and all(v in (0, 1) for v in clear):
            history = gfx_frame_graph.load_frame_history(frame_dir, trace)
            name = str(attachment["name"])
            changes = [*history.get("delete_events", {}).get(name, []),
                       *history.get("mutation_events", {}).get(name, [])]
            if history.get("status") == "verified" and not any(
                    clear_event["index"] <= change <= draw_id for change in changes):
                pixel = [int(clear[index]) * 255 for index in (2, 1, 0, 3)]
                initial_color = {"source": "verified_full_clear", "event": clear_event["index"],
                                 "bgra": pixel}
        if initial_color is None:
            missing.append("direct pre-draw attachment or proved full clear for this lifetime")
        fmt = gfx_observation.format_scope(direct)
        missing.extend(fmt.get("problems") or [])
        if (fmt.get("compared_channels") != "RGBA" or direct.get("pixel_format") != "RGBA8"
                or direct.get("origin") != "lower_left" or not (direct.get("color") or {}).get("file")
                or (direct.get("width"), direct.get("height")) !=
                (attachment.get("width"), attachment.get("height"))):
            missing.append("lossless original RGBA observation")
        if any(replay_input._gl_enum(target.get(field)) != 0x8ce0
               for field in ("draw_buffer", "read_buffer")):
            missing.append("observed COLOR_ATTACHMENT0 draw and read bindings")
        if draw["state"].get("framebuffer_srgb") is not False:
            missing.append("observed linear framebuffer state for the RGBA8 attachment")
        state = draw["state"]
        if (state.get("blend", {}).get("enabled") or state.get("depth", {}).get("test")
                or state.get("stencil", {}).get("test") or state.get("alpha_test", {}).get("enabled")
                or state.get("polygon", {}).get("offset_fill")):
            missing.append("enabled raster state extends beyond the observed offscreen contract")
        for field in ("depth", "stencil"):
            if (direct.get(field) or {}).get("status") != "not_present":
                missing.append(f"verified absence of original {field} attachment")
        if not missing:
            expected = direct["color"]
            seed = _offscreen_seed(frame_dir, initial_color, direct["width"], direct["height"])
            if seed == _offscreen_bgra(frame_dir, expected):
                return {"verdict": "inapplicable_reference", "scope": scope,
                        "problems": ["original RGBA output is identical to its initialization"]}
    result = {"verdict": "missing_original_observation" if missing else "eligible",
              "scope": scope, "problems": missing}
    if not missing:
        result["initial_color"] = initial_color
        result["post_color"] = direct["color"]
    return result


def _offscreen_seed(frame: Path, initial: dict, width: int, height: int) -> bytes:
    if initial.get("source") == "direct_pre_draw":
        return (frame / "blobs" / initial["file"]).read_bytes()
    return bytes(initial["bgra"]) * (width * height)


def _offscreen_bgra(frame: Path, observation: dict) -> bytes:
    original = (frame / "blobs" / observation["file"]).read_bytes()
    if replay_input.sha256_bytes(original) != observation["sha256"]:
        raise replay_input.ReplayInputError("invalid_original_output", observation["file"])
    if observation.get("pixel_format") != "RGBA8":
        return original
    return gfx_frame_pixels.swap_red_blue(original)


def _offscreen_package(frame: Path, trace: dict, seal: dict, facts: dict, directory: Path) -> dict:
    """Adapt the verified selected transaction to the legacy package vocabulary."""
    from automation import gfx_frame

    scope = facts["scope"]
    draw = _event(trace["_events"], scope["draw"])
    attachment = draw["target"]["color_attachment"]
    width, height = (attachment[key] for key in ("width", "height"))
    expected = facts["post_color"]
    forbidden = {expected["sha256"], replay_input.sha256_bytes(_offscreen_bgra(frame, expected))}
    # The staged view belongs to the verifier. Only the checked, content-addressed
    # package produced from it is mounted in the candidate's profile.
    view = directory / "selected-input"
    blobs = view / "blobs"
    blobs.mkdir(parents=True)
    names = gfx_frame.event_input_blob_names([draw])
    names.update(item["file"] for item in draw["program"]["shaders"])
    for name in names:
        if Path(name).name != name:
            raise replay_input.ReplayInputError("invalid_input_path", name)
        source = frame / "blobs" / name
        if _sha(source) in forbidden:
            raise replay_input.ReplayInputError("reference_leak", name)
        (blobs / name).symlink_to(source)
    seed = _offscreen_seed(frame, facts["initial_color"], width, height)
    seed_path = blobs / "derived-clear.bgra"
    seed_path.write_bytes(seed)
    drawable = {"samples": 0, "sample_buffers": 0, "depth_bits": 0, "stencil_bits": 0,
                "red_bits": 8, "green_bits": 8, "blue_bits": 8, "alpha_bits": 8,
                "width": width, "height": height}
    evidence = {
        "status": "proven", "identity": {"width": width, "height": height},
        "drawable": drawable,
        "prestate": {"color": {"source": "checkpoint", "file": seed_path.name,
                               "sha256": replay_input.sha256_bytes(seed)},
                     "depth": {"source": "not_required"}, "stencil": {"source": "not_required"}},
    }
    package = replay_input.build_package(
        frame_dir=view, trace={"_events": [draw]}, seal=seal, evidence=evidence,
        checkpoint_event=scope["draw"], draw_event=scope["draw"], width=width, height=height,
        resource=scope["resource"], out_dir=directory / "inputs")
    packaged = json.loads((Path(package["path"]) / "replay-input.json").read_text())
    if forbidden.intersection(item["sha256"] for item in packaged["files"]):
        raise replay_input.ReplayInputError("reference_leak", "offscreen reference payload")
    return package


def qualify_published_candidate(repo: Path, commit: str, directory: Path,
                                source: tuple, case: dict) -> dict:
    from automation import gfx_observation
    from automation.verification_manifest import EU4_EXECUTABLE_SHA256

    frame, trace, seal, trusted = source
    if seal.get("_verified") is not True:
        return {"verdict": "invalid_provenance", "problems": ["selected frame seal is unverified"]}
    tier = gfx_observation.authority(trace, seal)
    facts = preflight_reference(frame, trace, seal, trusted, case["selection"])
    original = trace.get("gl") or {}
    gl_identity = {key: original.get(key) for key in ("vendor", "renderer", "version")}
    architecture = trace.get("process_architecture")
    context = (original.get("cgl") or {}).get("profile")
    os_build = trace.get("macos_build")
    executable_sha = trace.get("executable_sha256")
    if facts["verdict"] == "eligible" and tier == "authentic":
        if not (isinstance(os_build, str) and os_build) or not executable_sha:
            facts["problems"].append("original executable or macOS build is unobserved")
        elif executable_sha != EU4_EXECUTABLE_SHA256:
            facts.update(verdict="invalid_provenance", problems=["original executable identity differs"])
        elif os_build != subprocess.check_output(
                ["/usr/sbin/sysctl", "-n", "kern.osversion"], text=True, timeout=5).strip():
            facts.update(verdict="inapplicable_environment", problems=["original macOS build differs"])
    if facts["verdict"] == "eligible":
        if architecture not in ("arm64", "x86_64"):
            facts["problems"].append("original process architecture is unobserved")
        if not all(gl_identity.values()) or context != "legacy":
            facts["problems"].append("original legacy GL driver or context is unobserved")
        if facts["problems"]:
            facts["verdict"] = "missing_original_observation"
    provenance = {"reference": case["reference"],
                  "evidence_tier": ({"authentic": "original-eu4", "synthetic": "synthetic"}.get(tier)
                                    if facts["verdict"] != "invalid_provenance" else None),
                  "original_environment": {"architecture": architecture, **gl_identity, "profile": context,
                                           "executable_sha256": executable_sha, "macos_build": os_build},
                  "original_evidence_verified": facts["verdict"] != "invalid_provenance"}
    if facts["verdict"] != "eligible":
        return {**facts, **provenance, "execution": "not_started"}
    package = _offscreen_package(frame, trace, seal, facts, directory)
    expected = facts["post_color"]
    comparison = directory / "trusted-post.bgra"
    comparison.write_bytes(_offscreen_bgra(frame, expected))
    result = qualify_candidate(
        repo, commit, directory, Path(package["path"]), comparison,
        {"package_sha256": package["package_sha256"], "expected_sha256": _sha(comparison),
         "architecture": architecture, "gl": {**gl_identity, "context_profile": "4096"}})
    result["scope"] = {**result.get("scope", {}), **facts["scope"],
                       "initial_color": facts["initial_color"], "post_color": expected}
    return {**result, **provenance}


def _required_observations(manifest: dict) -> dict:
    """The selected-draw contract comes from the verified input, not a fixture's assertions."""
    target = manifest["drawable"]
    state = manifest["state"]
    attributes = manifest["attributes"]
    draw = manifest["draw"]
    textures = {texture["unit"]: texture for texture in manifest["textures"]}
    uniforms = {}
    for item in manifest["program"]["uniforms"]:
        if item["type"] == "sampler":
            tex = textures[item["unit"]]
            levels = tex["levels"]
            sampler = tex["sampler"]
            if (tex["target"] != "2D" or len(levels) != 1 or levels[0]["level"] != 0
                    or levels[0]["internal_format"] != "RGBA8" or levels[0]["compressed"]
                    or replay_input._gl_enum(sampler.get("min")) not in (0x2600, 0x2601)):
                raise QualificationError("unsupported_observation", "sampler requires unsupported mip or format observation")
            params = [sampler[key] for key in (
                "min", "mag", "wrap_s", "wrap_t", "base_level", "max_level",
                "compare_mode", "compare_func", "min_lod", "max_lod", "lod_bias", "anisotropy")]
            uniforms[item["name"]] = {
                "unit": item["unit"], "format": 0x8058, "width": levels[0]["width"],
                "height": levels[0]["height"], "sha256": levels[0]["sha256"],
                "sampler": [int(value, 0) if isinstance(value, str) else value for value in params],
            }
        elif item["type"] == "float":
            uniforms[item["name"]] = {key: item[key] for key in ("components", "elements", "sha256")}
        else:
            raise QualificationError("unsupported_observation", f"uniform {item['name']} has unsupported type")
    if any(item.get("divisor") or item.get("integer") or not item.get("enabled")
           for item in attributes):
        raise QualificationError("unsupported_observation", "unsupported vertex attribute binding")
    restored = {
        "mode": draw["mode"], "count": draw["count"], "linked": 1,
        "gl_error": 0, "framebuffer_status": 0x8cd5, "draw_buffer": 0x8ce0,
        "viewport": state["viewport"], "scissor_enabled": int(state["scissor"]["enabled"]),
        "blend": int(state["blend"]["enabled"]), "depth_test": int(state["depth"]["test"]),
        "stencil_test": int(state["stencil"]["test"]), "cull": int(state["cull"]["enabled"]),
        "dither": int(state["dither"]), "color_mask": state["color_mask"],
        "active_uniforms": len(uniforms), "active_attributes": len(attributes),
        "uniforms": uniforms,
        "attributes": {
            item["name"]: {"location": item["index"], "components": item["components"],
                           "type": replay_input._gl_enum(item["gl_type"]), "stride": item["stride"],
                           "enabled": 1, "normalized": int(item["normalized"]),
                           "offset": max(0, item["offset"] - item["range_begin"]),
                           "sha256": item["data_sha256"]}
            for item in attributes
        },
    }
    if not draw["indexed"]:
        restored["first"] = draw["first"] - attributes[0]["first_vertex"]
    if state["scissor"]["enabled"]:
        restored["scissor"] = state["scissor"]["box"]
    restored.update({
        "polygon_mode": [replay_input._gl_enum(value) for value in state["polygon"]["mode"]],
        "polygon_offset": int(state["polygon"]["offset_fill"]),
        "logic_enabled": int(state["logic_op"]["enabled"]),
        "multisample": int(state["multisample"]),
        "framebuffer_srgb": int(state["framebuffer_srgb"]),
        "alpha_test": int(state["alpha_test"]["enabled"]),
    })
    if state["cull"]["enabled"]:
        restored["cull_mode"] = replay_input._gl_enum(state["cull"]["mode"])
        restored["front_face"] = replay_input._gl_enum(state["cull"]["front"])
    if state["logic_op"]["enabled"]:
        restored["logic_mode"] = replay_input._gl_enum(state["logic_op"]["mode"])
    if target["depth_bits"] == target["stencil_bits"] == 0:
        restored["read_buffer"] = 0x8ce0
        restored["attachments"] = {"color_type": 0x1702, "color_level": 0,
                                   "depth_type": 0, "stencil_type": 0,
                                   "format": 0x8c43 if state["framebuffer_srgb"] else 0x8058,
                                   "width": target["width"], "height": target["height"],
                                   "samples": target["samples"]}
    return {"restore": {**restored, "submitted": 0}, "post": {**restored, "submitted": 1}}


def qualify_candidate(repo: Path, commit: str, directory: Path, package: Path, expected: Path,
                      expectation: dict) -> dict:
    """Execute the compiled candidate with trusted GL draw/readback hooks."""
    from automation import gfx_gl_control_renderer as driver
    from automation import candidate_snapshot, dsh_receipts, launch_lease, native_build, qualification_sandbox

    try:
        package_record = _verified_input_package(package, expectation["package_sha256"])
        width, height = (package_record["manifest_document"]["identity"][name]
                         for name in ("width", "height"))
        reference_sha = expectation["expected_sha256"]
        reference = _reference_pixels(expected, reference_sha, width, height)
    except (OSError, QualificationError) as exc:
        return {"verdict": "invalid_provenance", "problems": [str(exc)]}
    manifest = package_record["manifest_document"]
    try:
        observed_state = _required_observations(manifest)
    except (KeyError, IndexError, TypeError, ValueError, QualificationError) as exc:
        return {"verdict": "missing_required_expectation", "problems": [str(exc)]}
    # Apple GL reports a trailing newline for shader strings lacking one.
    shaders = {}
    for shader in manifest["program"]["shaders"]:
        body = (package / shader["path"]).read_bytes()
        if not body.endswith(b"\n"):
            body += b"\n"
        shaders[shader["stage"]] = replay_input.sha256_bytes(body)
    for phase in observed_state.values():
        phase["shader_sha256"] = shaders
    if any(item["sha256"] == reference_sha for item in manifest["files"]):
        return {"verdict": "invalid_provenance", "problems": ["GL reference bytes overlap input"]}
    seed = (package / manifest["prestate"]["color"]["path"]).read_bytes()
    seed_sha = hashlib.sha256(seed).hexdigest()
    if seed_sha == reference_sha:
        return {"verdict": "inapplicable_reference", "problems": ["draw has no attachment effect"]}
    control = directory / "control.ctl"
    control.write_text("\n".join(driver._ctl_lines(manifest, package)) + "\n")

    input_source = "renderer/gl/eu4_gfx_draw_control.c"
    staged = directory / "candidate"
    digests = candidate_snapshot.materialize_commit(repo, commit, staged, (input_source,))
    observer = repo / "renderer/gl/eu4_gfx_draw_observer.c"
    digests[str(observer.relative_to(repo))] = _sha(observer)
    clang, sdk = native_build.qualification_toolchain("clang")
    build = directory / "build"
    build.mkdir()
    executable = build / "gl-candidate"
    target = expectation["architecture"]
    if target not in ("arm64", "x86_64"):
        raise QualificationError("unsupported OpenGL build architecture")
    flags = ("-arch", target, "-O2", "-Wno-deprecated-declarations")
    redirects = ("-Dmain=eu4_candidate_draw_main",
                 "-DglDrawArrays=eu4_observed_draw_arrays",
                 "-DglDrawElements=eu4_observed_draw_elements")
    candidate_object = build / "renderer.o"
    for arguments in (
            [*redirects, "-c", staged / input_source, "-o", candidate_object],
            [observer, candidate_object, "-framework", "OpenGL", "-o", executable]):
        built = native_build.qualification_compile(
            clang, sdk, [*flags, *arguments], build=build, readable=(staged, observer))
        if built.returncode:
            return {"verdict": "execution_failure", "problems": [built.stderr[-2500:]]}

    results = {}
    executable_digest = _sha(executable)
    transitions = expectation.get("repeat_count", 1)
    if transitions not in (1, 2):
        raise QualificationError("unsupported_observation", "only bounded one- or two-draw fixtures are supported")
    order = [(n, phase) for n in range(transitions) for phase in ("restore", "post")]
    for mode in ("draw", "omit"):
        work = directory / mode
        work.mkdir()
        with launch_lease.gpu_execution():
            observed = qualification_sandbox.run(
                [executable, mode, width, height, "--control", control, "--out", work],
                writable=work, readable=(package, control), graphics="gl",
                translated=target == "x86_64")
        allowed = {"execution.json", "result.bgra", "observed-context.txt",
                   "depth-after.f32", "stencil-after.u8"}
        allowed.update(f"observed-{n}-{phase}.bgra" for n, phase in order)
        if observed.returncode:
            return {"verdict": "execution_failure", "problems": [
                f"GL worker exit {observed.returncode}: {observed.stderr[-2500:]}"]}
        outputs = dsh_receipts.worker_outputs(work, allowed)
        if _sha(executable) != executable_digest:
            return {"verdict": "execution_failure", "problems": ["GL candidate executable changed"]}
        execution = json.loads((work / "execution.json").read_text())
        if execution.get("execution") != "completed":
            return {"verdict": "unsupported_candidate",
                    "problems": execution.get("missing") or [str(execution)]}
        rows = [json.loads(line) for line in observed.stdout.splitlines()]
        if [(row.get("transition"), row.get("phase")) for row in rows] != order:
            return {"verdict": "execution_failure", "problems": [
                "trusted observer did not report the declared ordered draw boundaries"]}
        steps = []
        for n in range(transitions):
            actual = {phase: rows[n * 2 + offset] for offset, phase in enumerate(("restore", "post"))}
            restored = (work / f"observed-{n}-restore.bgra").read_bytes()
            final = (work / f"observed-{n}-post.bgra").read_bytes()
            initial = seed if n == 0 or mode == "omit" else reference
            steps.append({"observation": actual,
                          "restore": compare_payloads(initial, restored, width, height),
                          "post": compare_payloads(reference, final, width, height),
                          "post_equals_seed": replay_input.sha256_bytes(final) == seed_sha})
        observations = work / "trusted-observations.json"
        observations.write_text(json.dumps(rows) + "\n")
        receipt, execution_receipt = dsh_receipts.write_receipt(work, {
            "schema": dsh_receipts.REVISION_SCHEMA, "execution": "completed", "execution_revision": commit,
            "scope": "selected-draw", "control": mode, "architecture": target,
            "source_digests": digests, "executable_sha256": _sha(executable),
            "recipe": native_build.qualification_recipe(clang, sdk, [*flags, *redirects]),
            "package_sha256": package_record["package_sha256"],
            "outputs": outputs + [{"file": observations.name, "bytes": observations.stat().st_size,
                                   "sha256": _sha(observations)}],
        })
        environment = dict(zip(("vendor", "renderer", "version", "context_profile"),
                               (work / "observed-context.txt").read_text().splitlines(), strict=True))
        results[mode] = {**steps[-1], "steps": steps, "environment": environment,
                         "receipt": str(receipt),
                         "receipt_digest": execution_receipt["receipt_digest"],
                         "outputs": execution_receipt["outputs"],
                         "renderer_artifact_sha256": _sha(work / "result.bgra")}

    for result in results.values():
        if any(result["environment"].get(key) != value
               for key, value in expectation["gl"].items()):
            return {"verdict": "candidate_environment_mismatch", "problems": ["observed GL environment differs"]}
    differences = []
    for n, (draw, omission) in enumerate(zip(results["draw"]["steps"], results["omit"]["steps"], strict=True)):
        for phase in ("restore", "post"):
            additional = expectation.get("observed_state", {}).get(phase, {})
            for field, expected_value in (additional | observed_state[phase]).items():
                actual = draw["observation"][phase].get(field)
                if expected_value != actual:
                    differences.append({"transition": n, "phase": phase, "field": field,
                                        "expected": expected_value, "actual": actual})
            if not draw[phase]["exact"]:
                differences.append({"transition": n, "phase": phase, "field": "attachment",
                                    "statistics": draw[phase]["statistics"]})
        if (not omission["restore"]["exact"] or not omission["post_equals_seed"]
                or omission["post"]["exact"]
                or any(
                    draw["observation"][phase] !=
                    (omission["observation"][phase] | {"submitted": int(phase == "post")})
                    or omission["observation"][phase]["submitted"] != 0
                    for phase in ("restore", "post"))):
            differences.append({"transition": n, "phase": "omit", "field": "omission_control",
                                "statistics": omission["post"]["statistics"]})
    earliest = differences[0] if differences else None
    problems = [f"transition {row['transition']} {row['phase']}.{row['field']} differs"
                for row in differences]
    output_names = [
        (Path(control["receipt"]).parent / item["file"]).relative_to(directory).as_posix()
        for control in results.values() for item in control["outputs"]
    ] + [Path(control["receipt"]).relative_to(directory).as_posix() for control in results.values()]
    return {
        "verdict": "different" if problems else "exact", "evidence_tier": "synthetic",
        "outputs": dsh_receipts.artifact_records(directory, output_names),
        "recipe": native_build.qualification_recipe(clang, sdk, [*flags, *redirects]),
        "environment": results["draw"]["environment"],
        "validation_contract": {"gl_observer_sha256": _sha(repo / "renderer/gl/eu4_gfx_draw_observer.c")},
        "execution": "completed", "independently_verified": True, "candidate": {
            "executable_sha256": _sha(executable), "source_digests": digests,
            "architecture": target,
        },
        "scope": {"observed_state": sorted(observed_state["restore"]), "attachment": "BGRA8",
                  "transitions": transitions},
        "coverage": ["restoration", "submission", "post-attachment", "draw-omission"],
        "earliest_observed_divergence": earliest, "controls": results, "problems": problems,
        "reference": {"package_sha256": expectation["package_sha256"],
                      "expected_sha256": reference_sha},
    }
