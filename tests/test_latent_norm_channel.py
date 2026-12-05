"""Поканальная нормировка переносимого перекрытия (latent_norm=channel) и её сила."""
import torch

from h3s import h3s_core as core
from h3s import h3s_gen as gen


def _stats(v):
    return gen.latent_reference_stats(v)


def test_alpha_zero_is_identity_and_half_is_halfway():
    ref = gen.latent_reference_stats(torch.randn(1, 4, 3, 2, 2) * 0.7 + 0.3)
    v = torch.randn(1, 4, 3, 2, 2) * 1.3 - 0.2
    full = gen.normalize_latent_channel(v.clone(), ref, 1.0)
    assert torch.allclose(gen.normalize_latent_channel(v.clone(), ref, 0.0), v)
    assert torch.allclose(gen.normalize_latent_channel(v.clone(), ref, 0.5), (v + full) / 2, atol=1e-5)


def test_full_match_hits_the_reference_per_channel():
    ref_src = torch.randn(1, 4, 3, 2, 2) * 2.0 + 1.0
    v = torch.randn(1, 4, 3, 2, 2) * 0.5 - 3.0
    out = gen.normalize_latent_channel(v, _stats(ref_src), 1.0)
    dims = (0, 2, 3, 4)
    assert torch.allclose(out.mean(dim=dims), ref_src.mean(dim=dims), atol=1e-4)
    assert torch.allclose(out.std(dim=dims), ref_src.std(dim=dims), atol=1e-4)


def test_scalar_only_reference_keeps_the_tensor():
    v = torch.randn(1, 4, 3, 2, 2)
    assert torch.allclose(gen.normalize_latent_channel(v, {"mean": 0.0, "std": 1.0}, 1.0), v)


def test_alpha_is_clamped_and_defaults_to_full():
    assert core.latent_norm_alpha({}) == 1.0
    assert core.latent_norm_alpha({"latent_norm_alpha": 0.5}) == 0.5
    assert core.latent_norm_alpha({"latent_norm_alpha": 5}) == 1.0
    assert core.latent_norm_alpha({"latent_norm_alpha": -1}) == 0.0
    assert core.latent_norm_alpha({"latent_norm_alpha": "0.25"}) == 0.25


def test_high_freq_of_flat_tensor_is_zero():
    flat = torch.full((1, 4, 3, 16, 16), 0.37)
    assert float(gen.latent_high_freq(flat).abs().max()) < 1e-6


def test_texture_norm_brings_high_freq_to_reference_and_keeps_the_level():
    """Мера приблизительная (ящичный фильтр 3x3 — грубый аналог блюра), поэтому проверяем то,
    что нам действительно нужно: ВЧ-энергия становится ближе к эталонной и попадает в допуск ~10 %,
    а средний уровень (яркость/цвет) при этом не уезжает."""
    ref_src = torch.randn(1, 4, 3, 16, 16) * 0.4
    ref = gen.latent_reference_stats(ref_src)
    v = torch.randn(1, 4, 3, 16, 16) * 2.0           # шумный вход: ВЧ разогнана
    out = gen.normalize_latent_texture(v, ref, 1.0)
    dims = (0, 2, 3, 4)
    hf = lambda x: gen.latent_high_freq(x).pow(2).mean(dim=dims).sqrt()
    hf_ref, hf_before, hf_after = hf(ref_src.float()), hf(v), hf(out)
    assert abs(float((hf_after - hf_ref).abs().max())) < abs(float((hf_before - hf_ref).abs().max()))
    assert float(((hf_after - hf_ref).abs() / hf_ref).max()) < 0.10
    assert torch.allclose(out.mean(dim=dims), v.mean(dim=dims), atol=1e-5)


def test_texture_alpha_zero_is_identity_and_half_is_halfway():
    ref = gen.latent_reference_stats(torch.randn(1, 4, 3, 8, 8) * 0.4)
    v = torch.randn(1, 4, 3, 8, 8) * 2.0
    full = gen.normalize_latent_texture(v.clone(), ref, 1.0)
    assert torch.allclose(gen.normalize_latent_texture(v.clone(), ref, 0.0), v)
    assert torch.allclose(gen.normalize_latent_texture(v.clone(), ref, 0.5), (v + full) / 2, atol=1e-5)


def test_texture_norm_without_hf_reference_keeps_tensor():
    v = torch.randn(1, 4, 3, 8, 8)
    assert torch.allclose(gen.normalize_latent_texture(v, {"mean": 0.0, "std": 1.0}, 1.0), v)
