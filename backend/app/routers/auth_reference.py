"""Backward-compatible import for A's handoff; register this router only once."""
from .auth import login, me, router

__all__ = ['login', 'me', 'router']
