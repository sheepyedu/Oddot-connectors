"""Oddot Feishu module, with local storage and injectable transports."""

from importlib import import_module

from .sync import FeishuConnector
from .transport import OfficialCLI, Problem, UserTokenHTTP

__all__ = ["FeishuConnector", "OfficialCLI", "Problem", "UserTokenHTTP", "oauth"]


def __getattr__(name):
    # Legacy CLI-only readers run without site-packages. OAuth is only needed
    # when a user explicitly selects a token-backed account.
    if name == "oauth":
        return import_module(".oauth", __name__)
    raise AttributeError(name)
