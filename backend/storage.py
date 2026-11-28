"""Pluggable photo storage: local instance/uploads by default, Cloudflare R2 or AWS S3 when S3_BUCKET is set."""
import os


def _storage_config() -> dict:
    """Resolve S3/R2 storage configuration from environment variables."""
    bucket = (os.environ.get("S3_BUCKET") or os.environ.get("R2_BUCKET") or "").strip()
    prefix = os.environ.get("S3_PREFIX", "veggie-photos").strip("/")
    account_id = os.environ.get("R2_ACCOUNT_ID", "").strip()
    endpoint_url = (
        os.environ.get("S3_ENDPOINT_URL")
        or os.environ.get("R2_ENDPOINT_URL")
        or (f"https://{account_id}.r2.cloudflarestorage.com" if account_id else "")
    ).strip().rstrip("/")
    public_url = (
        os.environ.get("S3_PUBLIC_URL") or os.environ.get("R2_PUBLIC_URL") or ""
    ).strip().rstrip("/")
    region = (
        os.environ.get("S3_REGION")
        or os.environ.get("AWS_REGION")
        or ("auto" if endpoint_url else "us-east-1")
    ).strip()
    access_key = (
        os.environ.get("S3_ACCESS_KEY_ID")
        or os.environ.get("R2_ACCESS_KEY_ID")
        or os.environ.get("AWS_ACCESS_KEY_ID")
        or ""
    ).strip() or None
    secret_key = (
        os.environ.get("S3_SECRET_ACCESS_KEY")
        or os.environ.get("R2_SECRET_ACCESS_KEY")
        or os.environ.get("AWS_SECRET_ACCESS_KEY")
        or ""
    ).strip() or None
    return {
        "bucket": bucket,
        "prefix": prefix,
        "endpoint_url": endpoint_url,
        "public_url": public_url,
        "region": region,
        "access_key": access_key,
        "secret_key": secret_key,
    }


def get_storage_status() -> dict:
    """Return active photo storage provider status without exposing credentials."""
    cfg = _storage_config()
    if cfg["bucket"]:
        provider = "cloudflare_r2" if "r2.cloudflarestorage.com" in cfg["endpoint_url"] else "s3"
        return {
            "provider": provider,
            "configured": True,
            "bucket": cfg["bucket"],
            "prefix": cfg["prefix"],
            "public_url_configured": bool(cfg["public_url"]),
        }
    return {
        "provider": "local_disk",
        "configured": False,
        "bucket": None,
        "prefix": cfg["prefix"],
        "public_url_configured": False,
    }


def _create_s3_client(cfg: dict):
    """Instantiate a boto3 S3 client configured for Cloudflare R2 or AWS S3."""
    import boto3
    from botocore.config import Config

    kwargs: dict = {"region_name": cfg["region"]}
    if cfg["endpoint_url"]:
        kwargs["endpoint_url"] = cfg["endpoint_url"]
        try:
            kwargs["config"] = Config(
                signature_version="s3v4",
                request_checksum_calculation="when_required",
                response_checksum_validation="when_required",
            )
        except TypeError:
            kwargs["config"] = Config(signature_version="s3v4")
    if cfg["access_key"] and cfg["secret_key"]:
        kwargs["aws_access_key_id"] = cfg["access_key"]
        kwargs["aws_secret_access_key"] = cfg["secret_key"]
    return boto3.client("s3", **kwargs)


def _extract_cloud_key(url: str, public_url: str) -> str | None:
    """Extract the object key from a saved cloud photo URL."""
    if not url:
        return None
    if public_url and url.startswith(f"{public_url}/"):
        return url[len(public_url) + 1 :]
    if url.startswith("/api/uploads/cloud/"):
        return url[len("/api/uploads/cloud/") :]
    for marker in (".amazonaws.com/", ".r2.dev/"):
        if marker in url:
            return url.split(marker, 1)[1]
    return None


def save_photo_bytes(
    content: bytes,
    stored_name: str,
    upload_folder: str,
    content_type: str = "image/jpeg",
) -> tuple[str, str | None]:
    """Save image bytes to Cloudflare R2 / AWS S3 (if S3_BUCKET set) or local disk."""
    cfg = _storage_config()
    if cfg["bucket"]:
        key = f"{cfg['prefix']}/{stored_name}" if cfg["prefix"] else stored_name
        s3 = _create_s3_client(cfg)
        s3.put_object(
            Bucket=cfg["bucket"],
            Key=key,
            Body=content,
            ContentType=content_type,
        )
        if cfg["public_url"]:
            url = f"{cfg['public_url']}/{key}"
        elif cfg["endpoint_url"]:
            # Private R2/S3-compatible bucket without a public CDN URL: proxy via backend route.
            url = f"/api/uploads/cloud/{key}"
        else:
            url = f"https://{cfg['bucket']}.s3.{cfg['region']}.amazonaws.com/{key}"
        return url, None

    os.makedirs(upload_folder, exist_ok=True)
    with open(os.path.join(upload_folder, stored_name), "wb") as f:
        f.write(content)
    return f"/api/uploads/{stored_name}", stored_name


def get_photo_bytes(key: str) -> tuple[bytes, str] | None:
    """Fetch image bytes and content type from Cloudflare R2 / AWS S3 by object key."""
    clean_key = (key or "").lstrip("/")
    if not clean_key or ".." in clean_key.split("/"):
        return None
    cfg = _storage_config()
    if not cfg["bucket"]:
        return None
    try:
        s3 = _create_s3_client(cfg)
        obj = s3.get_object(Bucket=cfg["bucket"], Key=clean_key)
        data = obj["Body"].read()
        content_type = obj.get("ContentType") or "application/octet-stream"
        return data, content_type
    except Exception:
        return None


def delete_photo_file(filename: str | None, upload_folder: str, url: str = "") -> None:
    """Delete a saved photo from Cloudflare R2 / AWS S3 or local disk."""
    cfg = _storage_config()
    key = _extract_cloud_key(url, cfg["public_url"])
    if cfg["bucket"] and key:
        try:
            s3 = _create_s3_client(cfg)
            s3.delete_object(Bucket=cfg["bucket"], Key=key)
        except Exception:
            pass
        return

    if filename:
        file_path = os.path.join(upload_folder, filename)
        if os.path.isfile(file_path):
            os.remove(file_path)
