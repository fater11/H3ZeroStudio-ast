from h3s import h3s_vocal as V, h3s_song_split as S

def test_disk_cache(tmp_path, monkeypatch):
    monkeypatch.setattr(V,"cache_dir",lambda:tmp_path)
    p=tmp_path/"audio.wav"
    p.write_bytes(b"first")
    key=V.key_for(p,"ru",{"mode":"fast"},None)
    assert V.read_cache(key) is None
    V.write_cache(key,{"words":[{"word":"a","start":0,"end":1}]})
    assert V.read_cache(key)["words"][0]["word"]=="a"
    p.write_bytes(b"second")
    assert V.key_for(p,"ru",{"mode":"fast"},None)!=key
    assert V.key_for(p,"en",{"mode":"fast"},None)!=V.key_for(p,"ru",{"mode":"fast"},None)

def test_fast_cache_hit_avoids_recognition(tmp_path,monkeypatch):
    monkeypatch.setattr(V,"cache_dir",lambda:tmp_path)
    monkeypatch.setattr(S,"local_model_dir",lambda:None)
    p=tmp_path/"song.wav"
    p.write_bytes(b"audio")
    calls=[]
    monkeypatch.setattr(S,"transcribe_words",lambda *a,**kw:calls.append(1) or [{"word":"a","start":0,"end":1}])
    monkeypatch.setattr(V,"rhythm",lambda p:{"bpm":120,"beats":[0,.5]})
    opts={"mode":"fast","device":"cpu"}
    assert not V.analyze(p,"ru",opts,lambda p:None)["cached"]
    assert V.analyze(p,"ru",opts,lambda p:None)["cached"]
    assert calls==[1]


def test_legacy_modes_always_cpu(tmp_path,monkeypatch):
    monkeypatch.setattr(V,"cache_dir",lambda:tmp_path)
    monkeypatch.setattr(S,"local_model_dir",lambda:None)
    p=tmp_path/"song.wav";p.write_bytes(b"audio")
    def transcribe(*a,**kw):
        assert kw["device"]=="cpu"
        return [{"word":"a","start":0,"end":1}]
    monkeypatch.setattr(S,"transcribe_words",transcribe)
    monkeypatch.setattr(V,"rhythm",lambda p:{"bpm":0,"beats":[]})
    assert V.analyze(p,"auto",{"mode":"music","device":"cuda:1","batch":True},lambda p:None)["device"]=="cpu"
    assert V.capabilities()["devices"]==[{"id":"cpu","name":"CPU"}]
