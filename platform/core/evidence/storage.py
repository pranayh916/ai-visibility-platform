"""S3-compatible object storage abstraction with tenant-scoped hash keys (P0-07)."""

from __future__ import annotations

import hashlib
import uuid
from abc import ABC, abstractmethod
from dataclasses import dataclass
from pathlib import Path

import boto3
from botocore.exceptions import ClientError

from core.config import Settings

ALLOWED_CONTENT_TYPES: frozenset[str] = frozenset(
    {
        "application/json",
        "text/plain",
        "text/html",
        "application/pdf",
        "text/csv",
        "application/octet-stream",
        "image/png",
        "image/jpeg",
        "image/webp",
    }
)


class StorageError(Exception):
    """Base exception for object storage errors."""


class StorageValidationError(StorageError):
    """Raised on disallowed content-type, oversized upload, or tenant key violation."""


class StorageAccessDeniedError(StorageError):
    """Raised when a tenant attempts to access another tenant's object key."""


class StorageNotFoundError(StorageError):
    """Raised when a requested object key does not exist."""


@dataclass(frozen=True)
class StoredObjectMetadata:
    tenant_id: str
    object_key: str
    content_sha256: str
    content_type: str
    byte_size: int
    storage_backend: str


def build_tenant_object_key(tenant_id: uuid.UUID | str, content_sha256: str) -> str:
    return f"tenant/{tenant_id}/evidence/{content_sha256}"


def assert_tenant_owns_key(tenant_id: uuid.UUID | str, object_key: str) -> None:
    expected_prefix = f"tenant/{tenant_id}/"
    if not object_key.startswith(expected_prefix) or ".." in object_key:
        raise StorageAccessDeniedError(
            f"Tenant {tenant_id} is not authorized to access object key '{object_key}'."
        )


def validate_upload(data: bytes, content_type: str, max_bytes: int) -> str:
    normalized_ct = content_type.split(";")[0].strip().lower()
    if normalized_ct not in ALLOWED_CONTENT_TYPES:
        raise StorageValidationError(f"Unsupported content type: '{normalized_ct}'.")
    if len(data) == 0:
        raise StorageValidationError("Empty object uploads are not allowed.")
    if len(data) > max_bytes:
        raise StorageValidationError(
            f"Object size {len(data)} bytes exceeds maximum limit of {max_bytes} bytes."
        )
    return normalized_ct


class ObjectStorage(ABC):
    backend_name: str

    def __init__(self, max_upload_bytes: int) -> None:
        self.max_upload_bytes = max_upload_bytes

    @abstractmethod
    def put_object(
        self, *, tenant_id: uuid.UUID | str, data: bytes, content_type: str
    ) -> StoredObjectMetadata: ...

    @abstractmethod
    def get_object(self, *, tenant_id: uuid.UUID | str, object_key: str) -> bytes: ...

    @abstractmethod
    def delete_object(self, *, tenant_id: uuid.UUID | str, object_key: str) -> None: ...

    @abstractmethod
    def generate_signed_url(
        self, *, tenant_id: uuid.UUID | str, object_key: str, expires_in_seconds: int = 300
    ) -> str | None: ...


class LocalObjectStorage(ObjectStorage):
    """Approved local development storage backend enforcing identical tenant-key isolation."""

    backend_name = "local"

    def __init__(self, root_dir: Path | str, max_upload_bytes: int) -> None:
        super().__init__(max_upload_bytes=max_upload_bytes)
        self.root_dir = Path(root_dir).resolve()
        self.root_dir.mkdir(parents=True, exist_ok=True)

    def _resolve_safe_path(self, tenant_id: uuid.UUID | str, object_key: str) -> Path:
        assert_tenant_owns_key(tenant_id, object_key)
        target = (self.root_dir / object_key).resolve()
        if self.root_dir not in target.parents:
            raise StorageAccessDeniedError("Resolved storage path escapes storage root.")
        return target

    def put_object(
        self, *, tenant_id: uuid.UUID | str, data: bytes, content_type: str
    ) -> StoredObjectMetadata:
        clean_ct = validate_upload(data, content_type, self.max_upload_bytes)
        digest = hashlib.sha256(data).hexdigest()
        key = build_tenant_object_key(tenant_id, digest)
        path = self._resolve_safe_path(tenant_id, key)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        return StoredObjectMetadata(
            tenant_id=str(tenant_id),
            object_key=key,
            content_sha256=digest,
            content_type=clean_ct,
            byte_size=len(data),
            storage_backend=self.backend_name,
        )

    def get_object(self, *, tenant_id: uuid.UUID | str, object_key: str) -> bytes:
        path = self._resolve_safe_path(tenant_id, object_key)
        if not path.exists():
            raise StorageNotFoundError(f"Object not found: {object_key}")
        return path.read_bytes()

    def delete_object(self, *, tenant_id: uuid.UUID | str, object_key: str) -> None:
        path = self._resolve_safe_path(tenant_id, object_key)
        if path.exists():
            path.unlink()

    def generate_signed_url(
        self, *, tenant_id: uuid.UUID | str, object_key: str, expires_in_seconds: int = 300
    ) -> str | None:
        assert_tenant_owns_key(tenant_id, object_key)
        return None


class S3ObjectStorage(ObjectStorage):
    """S3-compatible object storage backend (AWS S3, Cloudflare R2, MinIO, etc.)."""

    backend_name = "s3"

    def __init__(self, settings: Settings) -> None:
        super().__init__(max_upload_bytes=settings.storage_max_upload_bytes)
        self.bucket = settings.s3_bucket_name
        self._client = boto3.client(
            "s3",
            endpoint_url=settings.s3_endpoint_url or None,
            region_name=settings.s3_region,
            aws_access_key_id=settings.s3_access_key_id.get_secret_value() or None,
            aws_secret_access_key=settings.s3_secret_access_key.get_secret_value() or None,
        )

    def put_object(
        self, *, tenant_id: uuid.UUID | str, data: bytes, content_type: str
    ) -> StoredObjectMetadata:
        clean_ct = validate_upload(data, content_type, self.max_upload_bytes)
        digest = hashlib.sha256(data).hexdigest()
        key = build_tenant_object_key(tenant_id, digest)
        self._client.put_object(
            Bucket=self.bucket,
            Key=key,
            Body=data,
            ContentType=clean_ct,
            Metadata={"tenant_id": str(tenant_id), "sha256": digest},
        )
        return StoredObjectMetadata(
            tenant_id=str(tenant_id),
            object_key=key,
            content_sha256=digest,
            content_type=clean_ct,
            byte_size=len(data),
            storage_backend=self.backend_name,
        )

    def get_object(self, *, tenant_id: uuid.UUID | str, object_key: str) -> bytes:
        assert_tenant_owns_key(tenant_id, object_key)
        try:
            resp = self._client.get_object(Bucket=self.bucket, Key=object_key)
            return bytes(resp["Body"].read())
        except ClientError as exc:
            if exc.response.get("Error", {}).get("Code") in {"NoSuchKey", "404"}:
                raise StorageNotFoundError(f"Object not found: {object_key}") from exc
            raise StorageError(f"S3 get_object failed: {exc}") from exc

    def delete_object(self, *, tenant_id: uuid.UUID | str, object_key: str) -> None:
        assert_tenant_owns_key(tenant_id, object_key)
        self._client.delete_object(Bucket=self.bucket, Key=object_key)

    def generate_signed_url(
        self, *, tenant_id: uuid.UUID | str, object_key: str, expires_in_seconds: int = 300
    ) -> str | None:
        assert_tenant_owns_key(tenant_id, object_key)
        return str(
            self._client.generate_presigned_url(
                "get_object",
                Params={"Bucket": self.bucket, "Key": object_key},
                ExpiresIn=expires_in_seconds,
            )
        )


def create_object_storage(settings: Settings) -> ObjectStorage:
    if settings.storage_backend == "s3":
        return S3ObjectStorage(settings)
    return LocalObjectStorage(
        root_dir=settings.local_storage_path,
        max_upload_bytes=settings.storage_max_upload_bytes,
    )
