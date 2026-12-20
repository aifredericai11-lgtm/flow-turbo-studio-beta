"""Optional plugin adapters for Flow Studio Kit."""

from adapters.base import AdapterRegistry, BaseAdapter
from adapters.drive_rclone import RcloneOffloadAdapter
from adapters.hub_001 import Hub001Adapter
from adapters.llm_copilot import LLMCopilot
from adapters.viral_catalog_sync import ViralCatalogSyncAdapter, import_mp4_to_viral, sync_catalog
from adapters.webhook import HttpWebhookAdapter

__all__ = [
    "BaseAdapter",
    "AdapterRegistry",
    "HttpWebhookAdapter",
    "RcloneOffloadAdapter",
    "Hub001Adapter",
    "ViralCatalogSyncAdapter",
    "LLMCopilot",
    "sync_catalog",
    "import_mp4_to_viral",
]
