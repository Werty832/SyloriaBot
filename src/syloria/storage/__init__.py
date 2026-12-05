"""File storage adapters."""

from syloria.storage.base import Storage, StoredObject, build_object_key
from syloria.storage.local import LocalStorage

__all__ = ["LocalStorage", "Storage", "StoredObject", "build_object_key"]
