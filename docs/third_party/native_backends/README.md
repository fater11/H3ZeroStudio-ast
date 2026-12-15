# Embedded backends
Only the listed runtime modules are bundled. No sibling custom node is imported or required for these backends.
- LBH: https://github.com/LBH-123-AI/Comfyui_Minimax_h3_latent_Upscaler.git, commit f34cadb19f10fee7e36091b690cac39b4eb40573. See LBH-LICENSE.txt.
- Pixaroma: https://gitlab.com/pixaroma/ComfyUI-Pixaroma.git, commit f389185cc469a0b6cfaadd5eb3aef55f7c6d6383. See Pixaroma-LICENSE.txt.
- DENO: https://github.com/Deno2026/comfyui-deno-custom-nodes.git, commit 0baa7ab7949020bc92cb664cf42f89d19850ce9a. See DENO-LICENSE.txt.
- VEDA: https://github.com/veda-sparse/Veda-on-ComfyUI, installed package version 0.3.1 (local source snapshot; exact upstream commit unavailable). See VEDA-LICENSE.txt and VEDA-NOTICE.md.
- piFlow: https://github.com/Lakonik/ComfyUI-piFlow.git, commit f259c78d494b16536626617104383ec0d88c0960. See piFlow-LICENSE.txt.
Changes: local package namespaces; DENO metadata stub; piFlow H3-only adapter extraction and local LoRA mapping (no global monkeypatch); all other numerical kernels retained.

SageAttention 1.0.6 BSD-3-Clause license: retrieved from the original PyPI source distribution; see SageAttention-1.0.6-LICENSE.txt. VEDA predictor weights are not distributed.
