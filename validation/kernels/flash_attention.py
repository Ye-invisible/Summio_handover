"""Compatibility import for the correctly spelled FlashAttention module name."""

from .flahattn import flashattn_gqa_fwd_bhsd, flashattn_gqa_fwd_bhsd_prim

__all__ = ["flashattn_gqa_fwd_bhsd", "flashattn_gqa_fwd_bhsd_prim"]
