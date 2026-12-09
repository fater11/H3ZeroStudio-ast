# GigaAM-v4 in Series

The Series audio preparation panel supports Auto, GigaAM-v4 RNNT, Faster Whisper and Hybrid (CPU only). Auto selects the installed GigaAM runtime for Russian, English or automatic language selection; for other explicitly selected languages it uses Whisper. Existing text supplied in the lyrics field is never overwritten by recognition.

## Installation

The GigaAM model is optional. From the node directory, run `python h3s_gigaam.py --install` using the same Python executable that runs ComfyUI. For a Windows portable installation this is normally the embedded Python executable. This explicitly downloads the pinned GigaAM-v4 RNNT revision and verifies its SHA-256 file hashes. Transformers, Tokenizers and Hugging Face Hub are installed into private target directories under `ComfyUI/models/gigaam`, not into the main ComfyUI environment. The worker also requires the usual local Python packages torch, torchaudio, numpy, omegaconf, sentencepiece, soundfile, tqdm, requests and imageio-ffmpeg; install any missing packages in an appropriate isolated environment. No network download occurs during recognition.

The worker launches a separate CPU process, reads the local audio file, and returns RAW/E2E word timestamps. It uses bundled FFmpeg and has a 600-second timeout. Model files and runtime stamps participate in the audio cache key.

## Modes and limitations

- GigaAM: RAW timestamps with conservative expansion where the corresponding E2E word agrees; E2E words form the editable draft transcript.
- Whisper: original CPU pipeline.
- Hybrid: GigaAM primary, adds runs of at least two non-overlapping Whisper words. Conflicting and isolated candidates are reported, not silently substituted. Draft lyrics are constructed from merged words.

ASR estimates are not verified lyrics, especially for singing, repeated syllables and music. Short intervals or apparent pauses require listening before accepting a cut. User-supplied lyrics must be checked and aligned independently. A completed ASR job does not certify the script reviewer.

Upstream: https://huggingface.co/ai-sage/GigaAM-v4/tree/rnnt (MIT). Pinned revision: 9fe3ebf50c9e0cce5eed60d546938632238b6a96.
