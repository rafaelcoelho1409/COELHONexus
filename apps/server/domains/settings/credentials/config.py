from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class StorageLayout:
    # RustFS object paths for application settings and managed credentials.
    credentials: str = "settings/credentials.enc"
    kek: str = "settings/kek.key"
    settings: str = "settings/settings.json"


STORAGE = StorageLayout()


@dataclass(frozen=True, slots=True)
class RustFSClientConfig:
    """S3 client shape for the credential/settings blobs — one concept,
    tuned together (short timeouts + single attempt so a dead RustFS fails
    fast into the env fallback instead of stalling callers)."""

    connect_timeout_s: int = 3
    read_timeout_s: int = 5
    max_attempts: int = 1


RUSTFS_CLIENT = RustFSClientConfig()
