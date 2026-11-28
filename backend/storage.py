"""Pluggable photo storage: local instance/uploads by default, AWS S3 when S3_BUCKET is configured."""
import os


def save_photo_bytes(
    content: bytes,
    stored_name: str,
    upload_folder: str,
    content_type: str = "image/jpeg",
) -> tuple[str, str | None]:
    """Save image bytes to S3 (if S3_BUCKET set) or local disk, returning (url, local_filename)."""
    bucket = os.environ.get("S3_BUCKET", "").strip()
    if bucket:
        import boto3

        prefix = os.environ.get("S3_PREFIX", "veggie-photos").strip("/")
        key = f"{prefix}/{stored_name}"
        region = os.environ.get("AWS_REGION", "us-east-1")
        s3 = boto3.client("s3", region_name=region)
        s3.put_object(Bucket=bucket, Key=key, Body=content, ContentType=content_type)
        url = f"https://{bucket}.s3.{region}.amazonaws.com/{key}"
        return url, None

    os.makedirs(upload_folder, exist_ok=True)
    with open(os.path.join(upload_folder, stored_name), "wb") as f:
        f.write(content)
    return f"/api/uploads/{stored_name}", stored_name


def delete_photo_file(filename: str | None, upload_folder: str, url: str = "") -> None:
    bucket = os.environ.get("S3_BUCKET", "").strip()
    if bucket and url.startswith(f"https://{bucket}."):
        try:
            import boto3

            key = url.split(".amazonaws.com/", 1)[1]
            s3 = boto3.client("s3", region_name=os.environ.get("AWS_REGION", "us-east-1"))
            s3.delete_object(Bucket=bucket, Key=key)
        except Exception:
            pass
        return

    if filename:
        file_path = os.path.join(upload_folder, filename)
        if os.path.isfile(file_path):
            os.remove(file_path)
