"""Photo storage. Local disk by default, S3 when STORAGE_BACKEND=s3."""
import uuid
from pathlib import Path

from django.conf import settings


class LocalStorage:
    def save(self, data: bytes, ext: str) -> str:
        key = f"uploads/{uuid.uuid4().hex}.{ext}"
        path = Path(settings.MEDIA_ROOT) / key
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        return key

    def read(self, key: str) -> bytes:
        return (Path(settings.MEDIA_ROOT) / key).read_bytes()

    def url(self, key: str) -> str:
        return f"{settings.PUBLIC_BASE_URL}/media/{key}"


class S3Storage:
    def __init__(self):
        import boto3

        self.client = boto3.client(
            "s3",
            region_name=settings.S3_REGION,
            endpoint_url=settings.S3_ENDPOINT_URL or None,
        )

    def save(self, data: bytes, ext: str) -> str:
        key = f"uploads/{uuid.uuid4().hex}.{ext}"
        self.client.put_object(Bucket=settings.S3_BUCKET, Key=key, Body=data)
        return key

    def read(self, key: str) -> bytes:
        return self.client.get_object(Bucket=settings.S3_BUCKET, Key=key)["Body"].read()

    def url(self, key: str) -> str:
        return self.client.generate_presigned_url(
            "get_object", Params={"Bucket": settings.S3_BUCKET, "Key": key}, ExpiresIn=3600
        )


def get_storage():
    return S3Storage() if settings.STORAGE_BACKEND == "s3" else LocalStorage()
