"""Compatibility bridge for Faster Whisper with newer PyAV.

Faster Whisper 1.2.1 passes metadata_errors to av.open; PyAV 19 removed
that keyword. Use the supported ndarray input only on that exact failure.
No global monkeypatches and no dependency downgrade.
"""

def decode_mono_16k(path):
    import av
    import numpy as np
    resampler=av.AudioResampler(format="s16",layout="mono",rate=16000)
    chunks=[]
    with av.open(path,mode="r") as container:
        if not container.streams.audio:
            raise ValueError("No audio stream for speech recognition")
        for frame in container.decode(audio=0):
            frame.pts=None
            for converted in resampler.resample(frame):
                chunks.append(converted.to_ndarray().reshape(-1))
        for converted in resampler.resample(None):
            chunks.append(converted.to_ndarray().reshape(-1))
    if not chunks:
        raise ValueError("Empty audio stream for speech recognition")
    return np.concatenate(chunks).astype(np.float32)/32768.0


def transcribe(model,audio_path,**options):
    try:
        return model.transcribe(audio_path,**options)
    except TypeError as exc:
        if "metadata_errors" not in str(exc) or "unexpected keyword" not in str(exc):
            raise
    return model.transcribe(decode_mono_16k(audio_path),**options)
