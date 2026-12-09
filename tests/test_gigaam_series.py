from h3s import h3s_vocal as V, h3s_song_split as S, h3s_gigaam as G

def w(text,start,end):
    return {"word":text,"start":start,"end":end}

def test_engine_selection_keeps_legacy_cpu(monkeypatch):
    monkeypatch.setattr(G,"ready",lambda:True)
    assert S.series_cpu_options({"engine":"cuda","device":"cuda:1"})=={"mode":"fast","device":"cpu","batch":False,"force":False}
    assert S.series_cpu_options({"asr_engine":"gigaam","device":"cuda"})["device"]=="cpu"
    assert V.resolve_engine("ru",{"asr_engine":"auto"})=="gigaam"
    assert V.resolve_engine("ja",{"asr_engine":"auto"})=="whisper"
    assert V.resolve_engine("ru",{})=="whisper"
    monkeypatch.setattr(G,"ready",lambda:False)
    assert V.resolve_engine("ru",{"asr_engine":"auto"})=="whisper"
    assert V.resolve_engine("ru",{"asr_engine":"gigaam"})=="gigaam"

def test_raw_timing_never_trusts_different_words():
    rows=V.conservative_words([w("снег",1,1.04),w("движ",2,2.1)],
                             [w("Снег,",1,1.4),w("дрожь",2,2.9)])
    assert rows==[w("снег",1,1.4),w("движ",2,2.1)]

def test_hybrid_conflicts_not_duplicated():
    primary=[w("мандариновый",1,1.5),w("движ",1.6,2)]
    backup=[w("мандариновый",1,1.5),w("выживишь",1.6,2),
            w("ла",3,3.2),w("ла",3.3,3.5),w("случайное",5,5.2)]
    words,info=V.hybrid_words(primary,backup)
    assert [r["word"] for r in words]==["мандариновый","движ","ла","ла"]
    assert info=={"backup_added":2,"conflicts":1,"unconfirmed_singletons":1}

def test_gigaam_cache_and_lyrics(tmp_path,monkeypatch):
    p=tmp_path/"song.mp3";p.write_bytes(b"test")
    monkeypatch.setattr(V,"cache_dir",lambda:tmp_path/"cache")
    monkeypatch.setattr(G,"stamp",lambda root=None:["pin",["files"]])
    monkeypatch.setattr(V,"rhythm",lambda p:{"bpm":0,"beats":[]})
    calls=[]
    def fake(*a,**kw):
        calls.append(1)
        return {"heads":{"raw":{"words":[w("привет",1,1.2)]},
                         "e2e":{"words":[w("Привет!",1,1.5)]}},"seconds":1.0}
    monkeypatch.setattr(G,"transcribe",fake)
    monkeypatch.setattr(S,"local_model_dir",lambda:None)
    opts={"asr_engine":"gigaam","device":"cuda"}
    a=V.analyze(p,"ru",opts,lambda x:None)
    b=V.analyze(p,"ru",opts,lambda x:None)
    assert calls==[1] and b["cached"] and a["words"]==b["words"]
    assert a["device"]=="cpu" and a["words"]==[w("привет",1,1.5)]
    assert "Привет!" in a["lyrics"]
    assert V.key_for(p,"ru",{"asr_engine":"gigaam"},None)!=V.key_for(p,"ru",{"asr_engine":"whisper"},None)
    V.analyze(p,"ru",{**opts,"force":True},lambda x:None)
    assert calls==[1,1]

def test_hybrid_requires_whisper(tmp_path,monkeypatch):
    import pytest
    p=tmp_path/"song.mp3";p.write_bytes(b"test")
    monkeypatch.setattr(V,"cache_dir",lambda:tmp_path/"cache")
    monkeypatch.setattr(S,"local_model_dir",lambda:None)
    with pytest.raises(FileNotFoundError,match="Hybrid requires"):
        V.analyze(p,"ru",{"asr_engine":"hybrid"},lambda x:None)
