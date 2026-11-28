"""Tests for Cloudflare R2, AWS S3, and local photo storage."""
import io
import sys
import types

import pytest

from storage import delete_photo_file, get_photo_bytes, save_photo_bytes


class _FakeBody:
    def __init__(self, data: bytes):
        self._data = data

    def read(self) -> bytes:
        return self._data


class _FakeS3Client:
    def __init__(self):
        self.objects: dict[tuple[str, str], tuple[bytes, str]] = {}
        self.client_calls: list[dict] = []

    def put_object(self, Bucket, Key, Body, ContentType="application/octet-stream"):
        self.objects[(Bucket, Key)] = (Body, ContentType)

    def get_object(self, Bucket, Key):
        if (Bucket, Key) not in self.objects:
            raise KeyError(Key)
        data, content_type = self.objects[(Bucket, Key)]
        return {"Body": _FakeBody(data), "ContentType": content_type}

    def delete_object(self, Bucket, Key):
        self.objects.pop((Bucket, Key), None)


@pytest.fixture
def fake_boto3(monkeypatch):
    client = _FakeS3Client()

    def _client(service_name, **kwargs):
        assert service_name == "s3"
        client.client_calls.append(kwargs)
        return client

    fake_mod = types.SimpleNamespace(client=_client)
    monkeypatch.setitem(sys.modules, "boto3", fake_mod)
    for var in (
        "S3_BUCKET",
        "R2_BUCKET",
        "S3_PREFIX",
        "R2_ACCOUNT_ID",
        "S3_ENDPOINT_URL",
        "R2_ENDPOINT_URL",
        "S3_PUBLIC_URL",
        "R2_PUBLIC_URL",
        "S3_REGION",
        "AWS_REGION",
        "S3_ACCESS_KEY_ID",
        "R2_ACCESS_KEY_ID",
        "AWS_ACCESS_KEY_ID",
        "S3_SECRET_ACCESS_KEY",
        "R2_SECRET_ACCESS_KEY",
        "AWS_SECRET_ACCESS_KEY",
    ):
        monkeypatch.delenv(var, raising=False)
    return client


def test_r2_public_url_upload_and_delete(fake_boto3, tmp_path, monkeypatch):
    monkeypatch.setenv("R2_BUCKET", "veggie-photos-bucket")
    monkeypatch.setenv("S3_PREFIX", "stall-uploads")
    monkeypatch.setenv("R2_ACCOUNT_ID", "acct123456")
    monkeypatch.setenv("R2_PUBLIC_URL", "https://pub-demo123.r2.dev/")
    monkeypatch.setenv("R2_ACCESS_KEY_ID", "r2-key-id")
    monkeypatch.setenv("R2_SECRET_ACCESS_KEY", "r2-secret")

    url, local_name = save_photo_bytes(
        b"\xff\xd8\xff\xe0jpegdata",
        "vendor_1_abc.jpg",
        str(tmp_path),
        content_type="image/jpeg",
    )

    assert local_name is None
    assert url == "https://pub-demo123.r2.dev/stall-uploads/vendor_1_abc.jpg"
    assert ("veggie-photos-bucket", "stall-uploads/vendor_1_abc.jpg") in fake_boto3.objects

    call = fake_boto3.client_calls[0]
    assert call["endpoint_url"] == "https://acct123456.r2.cloudflarestorage.com"
    assert call["region_name"] == "auto"
    assert call["aws_access_key_id"] == "r2-key-id"
    assert call["aws_secret_access_key"] == "r2-secret"

    delete_photo_file(None, str(tmp_path), url)
    assert ("veggie-photos-bucket", "stall-uploads/vendor_1_abc.jpg") not in fake_boto3.objects


def test_r2_private_bucket_proxy_end_to_end(client, seeded, fake_boto3, monkeypatch):
    monkeypatch.setenv("S3_BUCKET", "private-r2-bucket")
    monkeypatch.setenv("S3_ENDPOINT_URL", "https://acct999.r2.cloudflarestorage.com")
    monkeypatch.setenv("AWS_ACCESS_KEY_ID", "r2-key")
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "r2-secret")

    login_res = client.post(
        "/api/auth/login", json={"phone": "9000000000", "password": "vendorpass"}
    )
    assert login_res.status_code == 200
    headers = {"Authorization": f"Bearer {login_res.get_json()['token']}"}

    upload_res = client.post(
        f"/api/vendors/{seeded['vendor_id']}/photos",
        headers=headers,
        data={
            "caption": "R2 tomatoes",
            "file": (io.BytesIO(b"\x89PNG\r\n\x1a\ndummy"), "tomatoes.png"),
        },
        content_type="multipart/form-data",
    )
    assert upload_res.status_code == 201
    photo = upload_res.get_json()
    assert photo["url"].startswith("/api/uploads/cloud/veggie-photos/")

    # Serve via backend proxy route
    served = client.get(photo["url"])
    assert served.status_code == 200
    assert served.data == b"\x89PNG\r\n\x1a\ndummy"
    assert served.mimetype == "image/png"

    # Path traversal blocked
    assert get_photo_bytes("../secret.txt") is None
    assert client.get("/api/uploads/cloud/missing/file.png").status_code == 404

    # Delete removes from R2 and DB
    del_res = client.delete(
        f"/api/vendors/{seeded['vendor_id']}/photos/{photo['id']}",
        headers=headers,
    )
    assert del_res.status_code == 200
    assert fake_boto3.objects == {}


def test_aws_s3_backward_compatibility(fake_boto3, tmp_path, monkeypatch):
    monkeypatch.setenv("S3_BUCKET", "my-aws-bucket")
    monkeypatch.setenv("AWS_REGION", "ap-south-1")

    url, local_name = save_photo_bytes(b"img", "pic.webp", str(tmp_path), "image/webp")
    assert local_name is None
    assert url == "https://my-aws-bucket.s3.ap-south-1.amazonaws.com/veggie-photos/pic.webp"
    assert "endpoint_url" not in fake_boto3.client_calls[0]

    delete_photo_file(None, str(tmp_path), url)
    assert fake_boto3.objects == {}
