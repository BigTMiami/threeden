"""Where the files themselves are kept: Amazon S3 on the testing server, and
SeaweedFS (an S3 stand-in) on the Mac. docs/dev_plan_files.md, "How it fits
together".

The API never handles a file's bytes. It signs short-lived links that let a
browser or phone upload straight to storage, or download from it, and it
asks storage whether an upload arrived. The worker deletes files that are
gone (app/files/tidy.py).

The tests use FakeStorage, which keeps sizes in a dict.
"""

from dataclasses import dataclass, field
from functools import lru_cache
from typing import Protocol
from urllib.parse import quote

import boto3
from botocore.config import Config
from botocore.exceptions import ClientError

from app.core.settings import get_settings

UPLOAD_SECONDS = 15 * 60
DOWNLOAD_SECONDS = 10 * 60

# Opened in the browser (or Quick Look). Anything else is downloaded, so an
# uploaded web page or SVG can't run code in someone's browser.
SHOWN_INLINE = {
    "image/jpeg",
    "image/png",
    "image/gif",
    "image/webp",
    "image/heic",
    "image/heif",
    "application/pdf",
    "text/plain",
}
SHOWN_INLINE_KINDS = ("audio/", "video/")


def disposition(name: str, content_type: str) -> tuple[str, str]:
    """How a download is labeled: (Content-Disposition, Content-Type)."""
    inline = content_type in SHOWN_INLINE or content_type.startswith(SHOWN_INLINE_KINDS)
    how = "inline" if inline else "attachment"
    shown_type = content_type if inline else "application/octet-stream"
    return f"{how}; filename*=UTF-8''{quote(name, safe='')}", shown_type


@dataclass
class UploadForm:
    """Where to send the file, and the form fields to send with it."""

    url: str
    fields: dict[str, str]


class Storage(Protocol):
    def upload_form(self, key: str, content_type: str, size: int, origin: str) -> UploadForm: ...
    def download_url(self, key: str, name: str, content_type: str, origin: str) -> str: ...
    def size(self, key: str) -> int | None: ...
    def delete(self, key: str) -> None: ...


class S3Storage:
    def __init__(self) -> None:
        settings = get_settings()
        self.bucket = settings.files_bucket
        self.endpoint = settings.files_endpoint or None
        self.same_origin = settings.files_public_url == "same-origin"
        self._settings = settings
        self.client = self._client(self.endpoint)

    def _client(self, endpoint: str | None):
        s = self._settings
        # Path-style addresses (host/bucket/key) for the stand-in, which Caddy
        # serves under /threeden-files; S3's own bucket.s3.amazonaws.com otherwise.
        style = "path" if self.endpoint else "virtual"
        return boto3.client(
            "s3",
            region_name=s.aws_region,
            endpoint_url=endpoint,
            aws_access_key_id=s.files_access_key_id or None,
            aws_secret_access_key=s.files_secret_access_key or None,
            config=Config(signature_version="s3v4", s3={"addressing_style": style}),
        )

    def _signer(self, origin: str):
        """The client that signs links. On the Mac, links go to the address
        the request came to (such as http://afmstudio.local:8080), where Caddy
        passes them on to the stand-in."""
        if self.same_origin and origin:
            return _client_for(origin)
        return self.client

    def upload_form(self, key: str, content_type: str, size: int, origin: str) -> UploadForm:
        # The link takes exactly this file: this type, this many bytes.
        post = self._signer(origin).generate_presigned_post(
            self.bucket,
            key,
            Fields={"Content-Type": content_type},
            Conditions=[{"Content-Type": content_type}, ["content-length-range", size, size]],
            ExpiresIn=UPLOAD_SECONDS,
        )
        return UploadForm(url=post["url"], fields=post["fields"])

    def download_url(self, key: str, name: str, content_type: str, origin: str) -> str:
        how, shown_type = disposition(name, content_type)
        return self._signer(origin).generate_presigned_url(
            "get_object",
            Params={
                "Bucket": self.bucket,
                "Key": key,
                "ResponseContentDisposition": how,
                "ResponseContentType": shown_type,
            },
            ExpiresIn=DOWNLOAD_SECONDS,
        )

    def size(self, key: str) -> int | None:
        try:
            return self.client.head_object(Bucket=self.bucket, Key=key)["ContentLength"]
        except ClientError as error:
            if error.response.get("Error", {}).get("Code") in ("404", "NoSuchKey", "NotFound"):
                return None
            raise

    def delete(self, key: str) -> None:
        self.client.delete_object(Bucket=self.bucket, Key=key)

    def make_bucket(self) -> None:
        """The stand-in's bucket, made if it's missing (on the Mac only; the
        testing server's comes from files_setup.sh)."""
        try:
            self.client.head_bucket(Bucket=self.bucket)
        except ClientError:
            self.client.create_bucket(Bucket=self.bucket)


@lru_cache(maxsize=16)
def _client_for(origin: str):
    """A signing client for one address (signing needs no network)."""
    storage = _storage()
    assert isinstance(storage, S3Storage)
    return storage._client(origin)


@dataclass
class FakeStorage:
    """For the tests: "uploading" is putting a size in `objects`."""

    objects: dict[str, int] = field(default_factory=dict)
    deleted: list[str] = field(default_factory=list)

    def upload_form(self, key: str, content_type: str, size: int, origin: str) -> UploadForm:
        return UploadForm(url="https://storage.test/bucket", fields={"key": key})

    def download_url(self, key: str, name: str, content_type: str, origin: str) -> str:
        return f"https://storage.test/bucket/{key}?name={quote(name)}"

    def size(self, key: str) -> int | None:
        return self.objects.get(key)

    def delete(self, key: str) -> None:
        self.objects.pop(key, None)
        self.deleted.append(key)


@lru_cache
def _storage() -> Storage | None:
    if not get_settings().files_bucket:
        return None
    storage = S3Storage()
    if storage.endpoint:
        storage.make_bucket()
    return storage


def get_storage() -> Storage | None:
    """The storage, or None where Files isn't set up. A FastAPI dependency
    (the tests swap in FakeStorage)."""
    return _storage()


def photo_key_for(account_id: object, photo_id: object) -> str:
    """Where a profile photo is kept (Cycle 19)."""
    return f"{get_settings().files_prefix}photos/{account_id}/{photo_id}"


def key_for(space_id: object, file_id: object) -> str:
    """Where a file is kept: never under its name, so renaming and moving it
    only change the database."""
    return f"{get_settings().files_prefix}files/{space_id}/{file_id}"
