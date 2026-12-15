# Video SR sources
Relay: MIT-declared comfyui-OreX, commit e30b0c1a8c8269e4939ec35631b18c8f54835fa8. Only the Relay implementation is included. H3Lab changes: unique node ID, isolated cache, FFmpeg discovery, no shortest truncation.
Kandinsky: https://github.com/PedroMarinhoDev/ComfyUI-KandinskySR commit a5ab693585df5d53686057f3edf5aae8bcbe66a1, GPL-3.0 and MIT components as described in upstream NOTICE. Only video and kernels are included. H3Lab registers its own legacy adapters; no external custom-node pack is imported.
