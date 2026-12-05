"""Application exception hierarchy.

Exceptions carry a stable machine-readable code and an HTTP status so the API
layer can translate them without leaking internal details to clients.
"""

from __future__ import annotations


class SyloriaError(Exception):
    """Base class for expected application errors."""

    code = "internal_error"
    status_code = 500
    default_message = "Internal server error"

    def __init__(self, message: str | None = None) -> None:
        super().__init__(message or self.default_message)
        self.message = message or self.default_message


class ConfigurationError(SyloriaError):
    code = "configuration_error"
    status_code = 500
    default_message = "Application configuration is invalid"


class StorageError(SyloriaError):
    code = "storage_error"
    status_code = 500
    default_message = "Storage operation failed"


class StoragePathError(StorageError):
    code = "storage_invalid_path"
    status_code = 400
    default_message = "Invalid storage object key"


class StorageObjectNotFound(StorageError):
    code = "storage_not_found"
    status_code = 404
    default_message = "Stored object not found"


class DatabaseUnavailableError(SyloriaError):
    code = "database_unavailable"
    status_code = 503
    default_message = "Database is unavailable"


class NotFoundError(SyloriaError):
    code = "not_found"
    status_code = 404
    default_message = "Object not found"
