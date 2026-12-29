"""Sparse director cues. No image inference and no global state."""
import re

CAMERAS = {
    "wide": "Wide establishing shot",
    "medium": "Medium shot",
    "close": "Close-up",
    "ots": "Over-the-shoulder shot",
    "detail": "Insert shot",
    "two": "Two-shot",
}
MOVES = {"static": "locked camera", "track": "tracking shot",
         "pan": "slow pan", "push": "slow push-in", "handheld": "handheld camera"}


def clean_cues(raw):
    if not isinstance(raw, dict):
        return {}
    cues = {}
    for key, choices in (("shot", CAMERAS), ("move", MOVES)):
        if isinstance(raw.get(key), str) and raw[key] in choices:
            cues[key] = raw[key]
    def safe(value, limit):
        if not isinstance(value, str) or not 0 < len(value) <= limit:
            return ""
        if not re.fullmatch(r"[a-zA-Z0-9 ,.'()/+&-]+", value):
            return ""
        return " ".join(value.split())
    for key, limit in (("place", 48), ("layout", 220)):
        value = safe(raw.get(key), limit)
        if value:
            cues[key] = value
    for key in ("positions", "outfits"):
        table = raw.get(key)
        if isinstance(table, dict):
            entries = {str(k): safe(v, 120) for k, v in table.items()
                       if re.fullmatch(r"[1-9]\d?", str(k)) and safe(v, 120)}
            if entries:
                cues[key] = dict(list(entries.items())[:16])
    return {"staging": cues} if cues else {}


def resolve(director, plan, index):
    """Replay changes up to this shot. Layout persists on return, poses do not."""
    if not director:
        return {}
    registry = director.get("visual_contract", {}).get("subjects", {})
    layouts, positions, outfits = {}, {}, {}
    place = shot = move = ""
    last_cuts = []
    explicit_shot = False
    active = False
    for i, row in enumerate(director["beats"][:index + 1]):
        cues = clean_cues(row.get("staging")).get("staging", {})
        active = active or bool(cues)
        if not active:
            continue
        extend = i > 0 and plan["beats"][i].get("link") == "extend"
        new = cues.get("place", place if extend else "")
        changed = new.casefold() != place.casefold()
        if changed or not new:
            positions.clear()
        place = new
        if place and cues.get("layout"):
            layouts.setdefault(place.casefold(), cues["layout"])
        for field, table in (("positions", positions), ("outfits", outfits)):
            table.update({k: v for k, v in cues.get(field, {}).items() if k in registry})
        if not extend or not shot:
            explicit_shot = "shot" in cues
            shot = cues.get("shot") or ("wide" if changed and place else "medium")
            if "shot" not in cues and last_cuts[-2:] == [shot, shot]:
                shot = "close" if shot == "medium" else "medium"
            move = cues.get("move", "")
            last_cuts.append(shot)
    if not active:
        return {}
    return dict(place=place, layout=layouts.get(place.casefold(), ""),
                positions=positions, outfits=outfits, shot=shot, move=move, explicit_shot=explicit_shot)


def directions(cues, subject, opening=""):
    if not cues:
        return ""
    parts = [cues.get("place"), cues.get("layout")]
    for key in re.findall(r"<Subject (\d+)>", subject):
        for field in ("positions", "outfits"):
            value = cues[field].get(key)
            if value:
                parts.append(f"<Subject {key}> {value}")
    framed = re.search(r"\b(?:(?:wide|medium|tight|full|long|establishing)(?:[- ](?:wide|medium|close|two))?[- ](?:shot|frame|view|angle|portrait|two-shot)|close[- ]?up|two[- ]shot|over[- ]the[- ]shoulder|insert shot)\b", opening[:160], re.I)
    if cues.get("explicit_shot") or not framed:
        parts.append(CAMERAS.get(cues["shot"]))
    parts.append(MOVES.get(cues["move"]))
    return " ".join(p.rstrip(".") + "." for p in parts if p)
