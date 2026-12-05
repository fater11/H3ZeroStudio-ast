"""Strict experimental native-format pi-H3 Full adapter support."""
import json

def header(path):
    with open(path,"rb") as f:
        n=int.from_bytes(f.read(8),"little")
        if not 0<n<=64*1024*1024:raise ValueError("Invalid safetensors header")
        return json.loads(f.read(n))

def is_full(path):
    h=header(path);m=h.get("__metadata__",{})
    return (m.get("modelutils_conversion")=="diffusers_minimax_h3_to_comfyui"
            and m.get("modelutils_adaln_unfold")=="rank8_affine_to_lora"
            and h.get("diffusion_model.blocks.0.adaln_proj.linear.lora_A.weight",{}).get("shape")==[8,2688]
            and not any(k.startswith("dwd_") for k in h))

def spec(h):
    """Return exact native LoRA key map and every logical target shape."""
    mapping={};shapes={}
    for k,v in h.items():
        if k=="__metadata__":continue
        if not k.startswith("diffusion_model."):raise ValueError(f"Unknown adapter key {k}")
        shape=v["shape"]
        if k.endswith(".lora_A.weight"):
            root=k[:-len(".lora_A.weight")]
            b=h.get(root+".lora_B.weight",{}).get("shape")
            if len(shape)!=2 or not b or len(b)!=2 or b[1]!=shape[0]:raise ValueError(f"Invalid LoRA pair {root}")
            target=root+".weight";shape=[b[0],shape[1]];mapping[root]=target
        elif k.endswith(".lora_B.weight"):
            if k[:-len(".lora_B.weight")]+".lora_A.weight" not in h:raise ValueError(f"Missing LoRA A {k}")
            continue
        elif k.endswith(".diff_b"):
            root=k[:-len(".diff_b")];target=root+".bias"
            if root+".lora_A.weight" not in h:raise ValueError(f"Missing LoRA root {root}")
        elif k.endswith(".set_weight"):
            root=k[:-len(".set_weight")];target=root if root.endswith(".bias") else root+".weight"
            mapping[root]=target
        else:raise ValueError(f"Unsupported adapter key {k}")
        if target in shapes:raise ValueError(f"Duplicate target {target}")
        shapes[target]=shape
    if len(shapes)!=257:raise ValueError(f"Expected 257 full adapter targets, got {len(shapes)}")
    return mapping,shapes

def validate(adapter,model):
    if not is_full(adapter):raise ValueError("Not a recognized native Full pi-H3 adapter")
    _,shapes=spec(header(adapter))
    base=header(model)
    base={k.removeprefix("model.").removeprefix("diffusion_model."):v for k,v in base.items() if k!="__metadata__"}
    bad=[(k,v,base.get(k.removeprefix("diffusion_model."),{}).get("shape")) for k,v in shapes.items()
         if base.get(k.removeprefix("diffusion_model."),{}).get("shape")!=v]
    if bad:raise ValueError(f"Full pi-H3 incompatible model: {len(bad)} targets; first {bad[:3]}")
    return len(shapes)

def apply(model,path):
    import comfy.utils,comfy.lora
    mapping,shapes=spec(header(path))
    sd=comfy.utils.load_torch_file(path,safe_load=True)
    patches=comfy.lora.load_lora(sd,mapping)
    if set(patches)!=set(shapes):
        raise ValueError(f"Full pi-H3 patch map incomplete: missing {sorted(set(shapes)-set(patches))[:8]}")
    m=model.clone()
    applied=set(m.add_patches(patches,1.0))
    if applied!=set(shapes):
        raise ValueError(f"Full pi-H3 model rejected {len(set(shapes)-applied)} patches")
    return m,len(applied)
