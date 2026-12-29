"""Read-only project audit and conservative cache recovery. No media deletion."""
from pathlib import Path
import hashlib
import json
import re
import time
import uuid
from . import h3s_library as lib

KEY = re.compile(r"[A-Za-z0-9_-]{1,128}\Z")


def digest(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(4 * 1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def safe_path(root, *parts):
    root = Path(root).resolve()
    p = root.joinpath(*parts).resolve()
    if not p.is_relative_to(root):
        raise ValueError("Reference outside allowed directory")
    return p


def referenced_keys(project):
    """Known generated take/cache keys, not arbitrary strings from prompts."""
    out = {}
    for kind, holders in (("seg", project.get("segments", [])), ("region", project.get("regions", []))):
        for holder in holders:
            if not isinstance(holder, dict):
                continue
            for r in [holder.get("result") or {}, *holder.get("takes", [])]:
                if not isinstance(r, dict):
                    continue
                rr = r.get("result") or r
                for key in (r.get("key"), rr.get("key"), rr.get("seg_key"), (rr.get("up") or {}).get("key")):
                    if isinstance(key, str) and KEY.fullmatch(key):
                        out[("r" if kind == "region" else "") + key] = (kind, key)
    return out


def _snapshot(pid):
    if not isinstance(pid, str) or lib.clean_id(pid) != pid:
        raise ValueError("Invalid project id")
    root = Path(lib.project_root(pid))
    path = Path(lib.projects_dir()) / (pid + ".json")
    with path.open(encoding="utf-8") as f:
        doc = json.load(f)
    if not isinstance(doc, dict) or not isinstance(doc.get("project"), dict) or doc["project"].get("id") != pid:
        raise ValueError("Invalid saved project snapshot")
    return root, path, doc


def check(pid, full=False):
    from . import h3s_av_latent as av
    from .h3s_cache_validation import load_av_cache, validate_av_cache
    from .h3s_gen import cache_file_structurally_valid
    root, path, doc = _snapshot(pid)
    project = doc["project"]
    issues, hashes, candidates, protected = [], {}, [], []
    checked = 0
    def issue(code, target, severity="error"):
        issues.append({"code":code,"target":str(target),"severity":severity})
    def inspect(p, label, immutable=False):
        nonlocal checked
        if not p.is_file() or p.stat().st_size == 0:
            issue("missing_or_empty", label)
            return False
        checked += 1
        if full and immutable:
            hashes[str(p.relative_to(root))] = digest(p)
        return True
    for kind in ("segments", "regions"):
        seen = set()
        for holder in project.get(kind, []):
            hid = holder.get("id")
            if not hid or hid in seen:
                issue("duplicate_or_missing_id", f"{kind}/{hid}")
            seen.add(hid)
            active = holder.get("active_take")
            if active and not any(t.get("id") == active for t in holder.get("takes", [])):
                issue("missing_active_take", f"{kind}/{hid}/{active}")
    for typ, sub, fn in sorted(lib._refs(project, set())):
        try:
            p = safe_path(lib._in() if typ=="input" else lib._out(), sub, fn)
            inspect(p, f"{typ}/{sub}/{fn}")
        except (ValueError, OSError):
            issue("unsafe_or_unreadable_reference", f"{typ}/{sub}/{fn}")
    for take, (kind, key) in referenced_keys(project).items():
        td = safe_path(root, "takes", take)
        cache = safe_path(root, "cache", f"{kind}_{key}.pt")
        frozen = safe_path(root, "frozen", f"seg_{key}.pt") if kind=="seg" else None
        sources = [safe_path(td,"latent.pt"), safe_path(td,"latent.safetensors")]
        valid_sources = []
        def valid(p):
            if not p.is_file(): return False
            try:
                if p.suffix == ".safetensors":
                    if full:
                        v,a,_ = av.load(str(p))
                        validate_av_cache({"v":v,"a":a}, str(p))
                    else:
                        return av.peek_header(str(p)).get("ok", False)
                elif full:
                    load_av_cache(str(p))
                else:
                    return cache_file_structurally_valid(str(p))
                return True
            except Exception:
                return False
        for p in sources:
            if p.exists():
                if inspect(p, str(p.relative_to(root)), immutable=True) and valid(p):
                    valid_sources.append(p)
                else:
                    issue("invalid_take", p.relative_to(root))
        recipe = safe_path(td,"recipe.json")
        if recipe.exists():
            if inspect(recipe, str(recipe.relative_to(root)), immutable=True):
                try:
                    r = json.loads(recipe.read_text(encoding="utf-8"))
                    if r.get("key") not in (None,take): issue("recipe_key_mismatch", recipe.relative_to(root))
                except (ValueError, OSError, AttributeError):
                    issue("invalid_recipe", recipe.relative_to(root))
        if frozen is not None and frozen.exists():
            if not valid(frozen): issue("invalid_frozen", frozen.relative_to(root))
            continue
        if cache.exists() and valid(cache):
            if not valid_sources:
                protected.append(str(cache.relative_to(root)))
                issue("cache_only_copy", cache.relative_to(root), "warning")
            continue
        if valid_sources:
            issue("cache_recoverable", cache.relative_to(root), "warning")
            candidates.append({"take":take,"cache":str(cache.relative_to(root))})
        else:
            issue("no_valid_latent", take, "warning")
    # Full verification compares immutable take files to the first successful full audit.
    baseline = safe_path(root,"integrity","sha256.json")
    if full and baseline.exists():
        old = json.loads(baseline.read_text(encoding="utf-8"))
        for rel, sha in hashes.items():
            if rel in old and old[rel] != sha:
                issue("sha256_changed", rel)
    if full and hashes and not any(x["severity"]=="error" for x in issues):
        # Extend baseline for new takes; never silently accept changed checksums.
        old = json.loads(baseline.read_text(encoding="utf-8")) if baseline.exists() else {}
        if any(k not in old for k in hashes):
            lib._write_json(str(baseline), {**old, **hashes})
    return {"id":pid,"full":bool(full),"checked":checked,"issues":issues,"recoverable":candidates,
            "hashed":len(hashes),"protected_cache":protected,"ok":not any(x["severity"]=="error" for x in issues)}


def recover(pid):
    """Restore only validated cache from durable takes. Back up metadata and bad cache first."""
    from . import h3s_store as store
    import shutil
    with lib._LOCK:
        root, path, doc = _snapshot(pid)
        report = check(pid, full=True)
        if any(x["code"] in ("sha256_changed","invalid_frozen","unsafe_or_unreadable_reference") for x in report["issues"]):
            raise ValueError("Integrity verification failed; restore original files from backup first")
        backup = root/"integrity"/("recovery-"+time.strftime("%Y%m%d-%H%M%S")+"-"+uuid.uuid4().hex[:8])
        backup.mkdir(parents=True, exist_ok=False)
        shutil.copy2(path, backup/"project.json")
        restored = []
        for row in report["recoverable"]:
            cache = safe_path(root, row["cache"])
            if cache.exists():
                shutil.copy2(cache, backup/cache.name)
            if store.restore(str(root), row["take"], str(cache)):
                restored.append(row["cache"])
        # Correct only derived list metadata, never timeline or take selection.
        p = doc["project"]
        meta = doc.setdefault("meta", {})
        meta["segments"] = len(p.get("segments", []))
        meta["done"] = sum(bool((s.get("result") or {}).get("video")) for s in p.get("segments", []))
        meta["assets"] = len(p.get("assets", []))
        lib._write_json(str(path), doc)
        return {"restored":restored,"backup":str(backup),"report":check(pid, full=False)}
