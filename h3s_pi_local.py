"""Experimental local RGB context correction. No learned face/skin parser.

A warm-colour candidate mask and edge weighting are conservative heuristics,
not semantic skin segmentation. Reference statistics are sampled from the
immutable opener, without spatial registration or changing the output master.
"""
import json
import torch
import torch.nn.functional as F

MODES = ("local_anchor_luma", "local_anchor_chroma", "local_anchor_hotspot", "local_anchor_protect")
# L1 luma, L2 chroma, L3 highlights, L4 stronger edge protection.
PARAMS = {
    MODES[0]: (.18, 0., 0., .65),
    MODES[1]: (.18, .12, 0., .65),
    MODES[2]: (.18, .12, .10, .65),
    MODES[3]: (.18, .12, .10, .90),
}
AREA_CAP = .35

def _blur(x,k):
    r=k//2
    x=F.avg_pool2d(F.pad(x,(r,r,0,0),mode="replicate"),(1,k),stride=1)
    return F.avg_pool2d(F.pad(x,(0,0,r,r),mode="replicate"),(k,1),stride=1)

def _components(frame):
    x=frame.permute(2,0,1).unsqueeze(0)
    r,g,b=x.unbind(1)
    y=(.2126*r+.7152*g+.0722*b).unsqueeze(1)
    # Opponent residuals; adding delta Y preserves both chroma coordinates.
    c=torch.cat((x[:,0:1]-y,x[:,2:3]-y),dim=1)
    warm=((r-g-.008)/.045).clamp(0,1)*((g-b+.005)/.045).clamp(0,1)
    visible=((y[:,0]-.12)/.12).clamp(0,1)*((.97-y[:,0])/.12).clamp(0,1)
    candidate=(warm*visible).unsqueeze(1)
    # Do not amplify texture; focus on the excess 5-to-31-pixel structures.
    smooth=_blur(y,5); broad=_blur(y,31)
    lum=smooth-broad
    chroma=_blur(c,5)-_blur(c,31)
    detail=(y-_blur(y,3)).abs()+.5*(c-_blur(c,3)).abs().amax(1,keepdim=True)
    return x,y,c,candidate,lum,chroma,detail,broad

def _q(x,q):
    return float(torch.quantile(x.float(),q))

def stats(frames):
    if not isinstance(frames,torch.Tensor) or frames.ndim!=4 or frames.shape[-1]!=3 or not len(frames):
        raise ValueError("Local Anchor: invalid opener")
    idx=torch.linspace(0,len(frames)-1,min(5,len(frames))).round().long()
    samples=frames[idx].detach().float().cpu().contiguous()
    if not bool(torch.isfinite(samples).all()):
        raise ValueError("Local Anchor: nonfinite opener")
    vals=[]
    for f in (samples.clamp(0,1)*255).round().div_(255):
        _,y,c,m,l,ch,_,b=_components(f)
        # Sparse samples from the colour candidate region; no fixed face box.
        good=m[0,0,::4,::4]>.55
        if good.any():
            vals.append(torch.stack([z[0,0,::4,::4][good] for z in
                (l.abs(),ch[:,0:1].abs(),ch[:,1:2].abs(),y,(y-b).clamp_min(0),c[:,0:1],c[:,1:2])],1))
    v=torch.cat(vals) if vals else torch.empty(0,7)
    if len(v)<32:
        return {"available":False,"samples":len(v)}
    return {"available":True,"samples":len(v),
            "luma":max(.008,_q(v[:,0],.80)),
            "chroma":[max(.005,_q(v[:,i],.80)) for i in (1,2)],
            "highlight":_q(v[:,3],.90),"highlight_local":max(.015,_q(v[:,4],.85)),
            "color_center":[_q(v[:,i],.50) for i in (5,6)],
            "color_radius":[max(.035,_q(v[:,i],.95)-_q(v[:,i],.05)) for i in (5,6)]}

def correct(frames,mode,anchor,log=lambda _:None):
    if mode not in MODES or not isinstance(anchor,dict) or "available" not in anchor:
        raise ValueError("Local Anchor: missing/invalid mode or opener stats")
    if frames.ndim!=4 or frames.shape[-1]!=3 or not len(frames) or not bool(torch.isfinite(frames).all()):
        raise ValueError("Local Anchor: invalid context RGB")
    out=frames.detach().float().cpu().clone().clamp_(0,1)
    ls,cs,hs,protect=PARAMS[mode]
    info={"mode":mode,"strengths":[ls,cs,hs,protect],"anchor":anchor,"frames":[]}
    if not anchor["available"]:
        info["skipped"]="insufficient opener color samples"
        log("  Local Anchor "+json.dumps(info,separators=(",",":")))
        return out,info
    for f in out:
        x,y,c,candidate,lum,chroma,detail,broad=_components(f)
        center=torch.tensor(anchor["color_center"]).reshape(1,2,1,1)
        radius=torch.tensor(anchor["color_radius"]).reshape(1,2,1,1)
        # Soft chroma similarity, not a classifier of race/ethnicity or identity.
        similarity=(1-((c-center).abs()/(radius*2)).amax(1,keepdim=True)).clamp(0,1)
        mask=_blur(candidate*similarity,9)*candidate
        edge=(detail/.035).clamp(0,1)
        mask=mask*(1-protect*edge)
        # Cap total soft-mask weight, not a hard spatial crop.
        mask=mask*min(1.,AREA_CAP/max(float(mask.mean()),1e-8))
        ly=-ls*mask*lum.sign()*(lum.abs()-anchor["luma"]).clamp(0,.15)
        limit=torch.tensor(anchor["chroma"]).reshape(1,2,1,1)
        dc=-cs*mask*chroma.sign()*(chroma.abs()-limit).clamp(0,.12)
        hotspot=torch.minimum((y-anchor["highlight"]).clamp_min(0),(y-broad-anchor["highlight_local"]).clamp_min(0))
        hy=-hs*mask*hotspot.clamp(0,.20)
        dy=ly+hy
        # Reconstruct RGB from Y, R-Y, B-Y, preserving luma for chroma-only delta.
        dr,db=dc[:,0:1],dc[:,1:2]
        dg=-(.2126*dr+.0722*db)/.7152
        delta=torch.cat((dy+dr,dy+dg,dy+db),dim=1)
        z=(x+delta).clamp(0,1)
        actual=(z-x).abs()
        f.copy_(z[0].permute(1,2,0))
        info["frames"].append({"mask_mean":float(mask.mean()),"luma_mean_abs":float(ly.abs().mean()),
            "chroma_mean_abs":float(dc.abs().mean()),"hotspot_mean_abs":float(hy.abs().mean()),
            "rgb_delta_max":float(actual.max()),"rgb_delta_mean":float(actual.mean())})
    info["mean"]={k:sum(r[k] for r in info["frames"])/len(info["frames"]) for k in info["frames"][0]}
    log("  Local Anchor "+json.dumps(info,separators=(",",":")))
    return out,info
