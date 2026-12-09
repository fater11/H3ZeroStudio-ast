"""Connected ComfyUI outputs must never silently receive a preview frame."""
import copy
import json
from pathlib import Path


def connected_outputs(prompt, node_id):
    """ComfyUI PROMPT contains actual execution links, not canvas widget metadata."""
    if not isinstance(prompt, dict) or node_id is None:
        return set()
    result = set()
    for node in prompt.values():
        if not isinstance(node, dict):
            continue
        for value in (node.get("inputs") or {}).values():
            if (isinstance(value, (tuple, list)) and len(value) == 2
                    and str(value[0]) == str(node_id)
                    and type(value[1]) is int and value[1] in (0, 1)):
                result.add(value[1])
    return result


def decode_final(ref, expected):
    import av
    import torch
    import folder_paths
    from .h3s_disk_chain import require_frame_ram
    from comfy.model_management import throw_exception_if_processing_interrupted
    root = Path(folder_paths.get_output_directory()).resolve()
    if not isinstance(ref, dict) or ref.get("type") != "output":
        raise RuntimeError("H3ZeroStudio: no valid assembled output file")
    path = (root / str(ref.get("subfolder", "")) / str(ref.get("filename", ""))).resolve()
    if not path.is_relative_to(root) or not path.is_file():
        raise RuntimeError("H3ZeroStudio: assembled MP4 is missing")
    with av.open(str(path)) as container:
        stream = container.streams.video[0]
        w, h = int(stream.codec_context.width), int(stream.codec_context.height)
        if expected < 1 or w < 1 or h < 1:
            raise RuntimeError("H3ZeroStudio: invalid assembled frame count or resolution")
        try:
            require_frame_ram(expected * h * w * 3 * 4 * 2, "connected IMAGE output")
        except RuntimeError as exc:
            raise RuntimeError("H3ZeroStudio: full MP4 is saved in Gallery; the connected IMAGE batch does not fit RAM. Disconnect the IMAGE wire and use internal streaming export, or shorten the output. " + str(exc)) from exc
        frames = torch.empty((expected, h, w, 3), dtype=torch.float32, device="cpu")
        count = 0
        for frame in container.decode(stream):
            if count >= expected:
                raise RuntimeError("H3ZeroStudio: assembled MP4 has more frames than reported")
            if count % 16 == 0:
                throw_exception_if_processing_interrupted()
            frames[count].copy_(torch.from_numpy(frame.to_ndarray(format="rgb24")))
            frames[count].div_(255.0)
            count += 1
        if count != expected:
            raise RuntimeError(f"H3ZeroStudio: assembled MP4 frame count mismatch: {count}/{expected}")
    return frames


def run(execute, project, prompt, node_id):
    ports = connected_outputs(prompt, node_id)
    if not ports:
        return execute(project)
    p = json.loads(project) if isinstance(project, str) else copy.deepcopy(project)
    # Keep the generation-only path (including prefix repair and cache reuse).
    images, audio, latent, info = execute(project)
    if not info.get("full"):
        if info.get("operation") not in ("generate", "colour"):
            raise RuntimeError("H3ZeroStudio: no full output; refusing to send preview to a connected node")
        run = p.setdefault("run", {})
        run.update(operation="assemble", only=-1, export_stream=True, export_pipe=True)
        images, audio, latent, info = execute(json.dumps(p, ensure_ascii=False))
    full = info.get("full") or {}
    count = int(full.get("frames") or 0)
    if count < 1 or not full.get("video"):
        raise RuntimeError("H3ZeroStudio: assembly did not produce a movie; refusing preview output")
    if 0 in ports and int(images.shape[0]) != count:
        images = decode_final(full["video"], count)
    if 0 in ports and int(images.shape[0]) != count:
        raise RuntimeError("H3ZeroStudio: incomplete IMAGE output")
    return images, audio, latent, info
