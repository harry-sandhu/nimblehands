"""nimblehands: an MCP server for desktop control on Linux (Hyprland, Sway,
KDE), with an experimental Windows backend.
"""

from ._session import fill_environment

__all__ = ["main"]


def main(argv: list[str] | None = None) -> None:
    # Before the server is imported: the backend decides which compositor
    # it's on as soon as it loads.
    fill_environment()
    from .server import main as serve

    serve(argv)
