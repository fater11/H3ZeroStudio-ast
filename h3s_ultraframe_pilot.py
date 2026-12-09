"""Opt-in standalone Ref2VA UltraFrame pilot; not a timeline generation preset."""
from pathlib import Path
import importlib
import sys
import types
from . import h3s_experimental as E

STOCK = {"minimax_h3_ref2va_pruned_int8_convrot.safetensors",
         "minimax_h3_ref2va_pruned_bf16.safetensors"}
CANDIDATES = {"minimax-h3-pruned-ref-delta-fused-r1024-comfy-int8-convrot.safetensors",
              "minimax-h3_singularity_ref2va_pruned_v1.3_int8.safetensors"}
MISSING = "(compatible pruned Ref2VA checkpoint required)"

def verify_shapes(path):
    """Check all direct replacements and LoRA targets before loading a large checkpoint."""
    import struct,json
    def header(p):
        with open(p,"rb") as f:
            n=struct.unpack("<Q",f.read(8))[0]
            if not 0<n<100_000_000:raise ValueError("Invalid safetensors header")
            return json.loads(f.read(n))
    base={k.removeprefix("model.diffusion_model."):v for k,v in header(path).items() if k!="__metadata__"}
    adapter=header(E.home()/"UltraFrame"/E.WEIGHTS["UltraFrame"][2])
    if base.get("adaln_t_table",{}).get("shape")!=[1025,8]:
        raise ValueError("UltraFrame requires the original 8-channel time embedding")
    checked=0
    for k,v in adapter.items():
        if k=="__metadata__" or k.startswith("dwd_") or k.endswith((".weight_scale",".comfy_quant",".scale_input",".scale_weight",".alpha",".lora_B.weight")):continue
        if k.endswith(".lora_A.weight"):
            target=k.replace(".lora_A.weight",".weight")
            expected=[adapter[k.replace(".lora_A.weight",".lora_B.weight")]["shape"][0],v["shape"][1]]
        else:target,expected=k,v["shape"]
        if base.get(target,{}).get("shape")!=expected:
            raise ValueError("UltraFrame incompatible tensor: "+target)
        checked+=1
    return checked

CATEGORY = "H3ZeroStudio Lab/Experimental/UltraFrame"

def stock_models():
    import folder_paths
    return [n for n in folder_paths.get_filename_list("diffusion_models")
            if Path(n.replace("\\","/")).name.lower() in STOCK|CANDIDATES]

def _runtime():
    p=E._source("UltraFrame")
    name="_h3lab_ultraframe_"+E.ULTRA_REV[:8]
    if name not in sys.modules:
        pkg=types.ModuleType(name);pkg.__path__=[str(p)];pkg.__package__=name
        sys.modules[name]=pkg
    # Import the runtime only, not nodes.py/__init__.py (global registration and SOL presets).
    return importlib.import_module(name+".dwd_runtime")

def strict_kitchen(q,k,v,heads,mask=None,attn_precision=None,skip_reshape=False,skip_output_reshape=False,**kw):
    import torch
    from comfy.ldm.modules import attention as A
    # Kitchen's FP32 exception calls SDPA. Route this case to native sub-quadratic dense instead.
    fn=A.attention_sub_quad if kw.get("low_precision_attention",True) is False and q.dtype==torch.float32 else A.attention_comfy_kitchen_int8
    return fn(q,k,v,heads,mask=mask,attn_precision=attn_precision,skip_reshape=skip_reshape,
              skip_output_reshape=skip_output_reshape,**kw)

def schedules(model,mode):
    import torch
    if mode not in ("2+1","3+1"):raise ValueError("Choose 2+1 or 3+1")
    n,split,scale=(3,2,.45) if mode=="2+1" else (4,3,.70)
    raw=torch.linspace(.96,.96*scale/(n-1+scale),n)
    sampling=model.get_model_object("model_sampling")
    sigmas=torch.tensor([sampling.percent_to_sigma(1-float(t)) for t in raw],dtype=torch.float32)
    sigmas=torch.cat([sigmas,torch.zeros(1)])
    if not torch.all(sigmas[:-1]>sigmas[1:]):raise RuntimeError("UltraFrame schedule is not strictly descending")
    return sigmas[:split+1],sigmas[split:]

class ZL_H3UltraFramePilotLoader:
    CATEGORY=CATEGORY
    RETURN_TYPES=("MODEL",)
    FUNCTION="load"
    @classmethod
    def INPUT_TYPES(cls):
        return {"required":{"model_name":(stock_models() or [MISSING],)}}
    def load(self,model_name):
        if model_name not in stock_models():raise ValueError("Install the official pruned Ref2VA checkpoint or a structurally verified experimental candidate. Other Turbo merges are not supported.")
        if not E.ready("UltraFrame"):raise RuntimeError("Install the verified UltraFrame adapter first.")
        import comfy.sd,comfy.utils,comfy.lora,folder_paths
        from . import h3s_accel as A
        from .h3s_gen import apply_shift
        if not A._kitchen_ok():raise RuntimeError("UltraFrame pilot requires Kitchen INT8 attention; no SDPA/SOL fallback.")
        from comfy.ldm.modules import attention as attn
        if not callable(getattr(attn,"attention_sub_quad",None)):
            raise RuntimeError("Missing native sub-quadratic FP32 attention")
        path=folder_paths.get_full_path_or_raise("diffusion_models",model_name)
        count=verify_shapes(path)
        print(f"[UltraFrame pilot] checked {count} tensor targets; modified checkpoint quality is experimental",flush=True)
        model=comfy.sd.load_diffusion_model(path,model_options={})
        if model is None:raise RuntimeError("Could not load official Ref2VA checkpoint")
        runtime=_runtime()
        config=model.model.model_config.unet_config
        key=config.get("image_model")
        if key not in runtime.ADAPTER_KEY_RULES or key not in runtime.DWD_HEAD_PATCHES:
            raise ValueError("Not a supported native H3 model")
        state=comfy.utils.load_torch_file(str(E.home()/"UltraFrame"/E.WEIGHTS["UltraFrame"][2]),safe_load=True)
        for k in list(state):
            if k.startswith("dwd_deseam3d."):state.pop(k)
        head={k:state.pop(k) for k in list(state) if k.startswith("dwd_")}
        if not head:raise RuntimeError("DWD pixel head missing")
        old_hook=comfy.lora.model_lora_keys_unet
        try:
            model=runtime.patch_model_with_adapter(model,state,runtime.ADAPTER_KEY_RULES[key](config),1.0)
        finally:
            # Upstream needs a temporary LoRA mapping hook; never leave it globally installed.
            comfy.lora.model_lora_keys_unet=old_hook
        model=runtime.DWD_HEAD_PATCHES[key](model,head,runtime.load_adapter_module)
        model=apply_shift(model,12.0,6.0)
        model.set_model_optimized_attention(strict_kitchen)
        model.model_options["_h3lab_ultraframe_pilot"]=True
        return (model,)

class ZL_H3UltraFramePilotConfig:
    CATEGORY=CATEGORY
    RETURN_TYPES=("INT","INT","INT","INT","INT","SIGMAS","SIGMAS")
    RETURN_NAMES=("low_width","low_height","high_width","high_height","frames","stage1","stage2")
    FUNCTION="configure"
    @classmethod
    def INPUT_TYPES(cls):
        dim=lambda v:("INT",{"default":v,"min":256,"max":2560,"step":32})
        return {"required":{"model":("MODEL",),"mode":(["2+1","3+1"],),
            "low_width":dim(384),"low_height":dim(672),"high_width":dim(768),"high_height":dim(1344),
            "frames":("INT",{"default":124,"min":22,"max":362,"step":17})}}
    def configure(self,model,mode,low_width,low_height,high_width,high_height,frames):
        if not model.model_options.get("_h3lab_ultraframe_pilot"):raise ValueError("Connect the UltraFrame pilot loader")
        dims=(low_width,low_height,high_width,high_height)
        if any(x<256 or x%32 for x in dims) or high_width<low_width or high_height<low_height:raise ValueError("Invalid mod-32 resolution")
        if not 22<=frames<=362 or (frames-5)%17:raise ValueError("Use the H3 17k+5 frame grid")
        a,b=schedules(model,mode)
        return (*dims,frames,a,b)

class ZL_H3UltraFramePilotDecode:
    CATEGORY=CATEGORY
    RETURN_TYPES=("IMAGE",)
    FUNCTION="decode"
    @classmethod
    def INPUT_TYPES(cls):return {"required":{"samples":("LATENT",)}}
    def decode(self,samples):
        return (_runtime().get_dwd_pixels(samples),)

class ZL_H3UltraFramePilotExtend:
    CATEGORY=CATEGORY
    RETURN_TYPES=("LATENT","INT","INT")
    RETURN_NAMES=("stage1_latent","trim_prev_frames","overlap_frames")
    FUNCTION="splice"
    @classmethod
    def INPUT_TYPES(cls):
        return {"required":{"target_latent":("LATENT",),"previous_stage1_latent":("LATENT",)}}
    def splice(self,target_latent,previous_stage1_latent):
        _runtime()
        package="_h3lab_ultraframe_"+E.ULTRA_REV[:8]
        ext=importlib.import_module(package+".extend_nodes")
        result=ext.splice_stage1_continuation(target_latent=target_latent,
                    previous_stage1_latent=previous_stage1_latent,
                    overlap_frames=17,continue_audio=True)
        if tuple(result[1:]) != (5,17):
            raise RuntimeError("UltraFrame pilot unexpected seam trim: "+str(result[1:]))
        return result

NODE_CLASS_MAPPINGS={c.__name__:c for c in (ZL_H3UltraFramePilotLoader,ZL_H3UltraFramePilotConfig,ZL_H3UltraFramePilotDecode,ZL_H3UltraFramePilotExtend)}
NODE_DISPLAY_NAME_MAPPINGS={"ZL_H3UltraFramePilotLoader":"UltraFrame Ref2VA Loader (pilot)",
"ZL_H3UltraFramePilotConfig":"UltraFrame 2+1 / 3+1 Config (pilot)",
"ZL_H3UltraFramePilotDecode":"UltraFrame DWD Pixels (pilot)"}
