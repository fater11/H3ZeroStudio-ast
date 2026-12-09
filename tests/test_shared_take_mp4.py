import os
import torch
import av
from h3s import h3s_media as media, h3s_store as store, h3s_stream_export as pipe

def test_shared_take_exact_trim_and_audio(tmp_path):
    d=str(tmp_path)
    frames=torch.rand(39,64,96,3)
    v=torch.zeros(1,24,12,4,6)
    wave=torch.zeros(2,78000)
    master=store.save_master(d,"test",v,frames,24,shared=True,waveform=wave,sample_rate=48000,overlap=22)
    assert master and media.decoded_frame_count(master)==39
    editor=os.path.join(d,"seg_test.mp4")
    assert store.link_editor_master(master,editor)
    assert os.path.samefile(master,editor)
    assert media.video_info(editor)["has_audio"]
    plan={"project_dir":d,"width":96,"height":64,"fps":24}
    entry={"path":master,"frames":39,"overlap":22}
    clip=os.path.join(d,"trim.mp4")
    assert pipe._copy_shared_clip(plan,entry,17,clip)
    assert torch.equal(media.read_frames(master)[22:],media.read_frames(clip))
    assert not media.video_info(clip)["has_audio"]
    assert store.load_master(d,"test",v).shape==frames.shape

def test_shared_copy_accepts_exact_partial_end_but_refuses_invalid_source(tmp_path):
    d=str(tmp_path)
    frames=torch.zeros(39,64,96,3)
    v=torch.zeros(1,24,12,4,6)
    master=store.save_master(d,"test",v,frames,24,shared=True,overlap=22)
    plan={"project_dir":d,"width":96,"height":64,"fps":24}
    entry={"path":master,"frames":39,"overlap":22}
    trimmed=os.path.join(d,"tail_trim.mp4")
    assert pipe._copy_shared_clip(plan,entry,16,trimmed)
    assert media.decoded_frame_count(trimmed)==16
    assert torch.equal(media.read_frames(master)[22:38],media.read_frames(trimmed))
    assert not pipe._copy_shared_clip(plan,entry,18,os.path.join(d,"too_long.mp4"))
    assert not pipe._copy_shared_clip(plan,entry,0,os.path.join(d,"empty.mp4"))
    assert not pipe._copy_shared_clip(plan,{**entry,"overlap":21},16,os.path.join(d,"not_idr.mp4"))
    os.remove(master+".json")
    assert not pipe._copy_shared_clip(plan,entry,17,os.path.join(d,"bad.mp4"))
