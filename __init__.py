"""ComfyUI-H3MD-Character-Sheet-Designer - character sheets drawn by Qwen Image 2.1, in one point-and-click panel.

Part of the H3MD tool line (H3MD Director, H3MD Expression); installs and runs on its own.
The whole grid is drawn in one pass for consistency, then every cell is redrawn in HD and assembled.
"""
from .csd.version import VERSION
from .csd.nodes import NODE_CLASS_MAPPINGS, NODE_DISPLAY_NAME_MAPPINGS
from .csd import routes as _routes

_routes.register_routes()
WEB_DIRECTORY = "./web"

__all__ = ["NODE_CLASS_MAPPINGS", "NODE_DISPLAY_NAME_MAPPINGS", "WEB_DIRECTORY", "VERSION"]
