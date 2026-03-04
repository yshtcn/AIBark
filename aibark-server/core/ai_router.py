"""
Legacy module - routing is now handled by ai_handler.process_message().
This module only exposes match_by_keywords for backward compatibility.
"""
from core.ai_handler import match_by_keywords

__all__ = ["match_by_keywords"]
