"""Environment settings (defined in core/settings.py so the ingestion CLI shares them)."""
from core.settings import Settings, get_settings

__all__ = ["Settings", "get_settings"]
