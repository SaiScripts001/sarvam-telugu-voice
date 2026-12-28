"""Object storage abstraction: S3-compatible via env, local media fallback."""
import os
from pathlib import Path
def media_dir():
    p=Path(os.environ.get("ANVAYA_MEDIA_DIR") or Path(__file__).resolve().parents[2]/"data"/"media")
    p.mkdir(parents=True,exist_ok=True); return p
def _bucket(): return os.environ.get("ANVAYA_S3_BUCKET","").strip()
def backend_name(): return "s3" if _bucket() else "local"
def _client():
    import boto3
    kw={}
    if os.environ.get("ANVAYA_S3_ENDPOINT"): kw["endpoint_url"]=os.environ["ANVAYA_S3_ENDPOINT"]
    if os.environ.get("ANVAYA_S3_REGION"): kw["region_name"]=os.environ["ANVAYA_S3_REGION"]
    return boto3.client("s3",**kw)  # credentials from standard AWS env / IAM, never hardcoded
def _key(name): return (os.environ.get("ANVAYA_S3_PREFIX","anvaya/media/").strip("/")+"/"+Path(name).name)
def put(name,data,content_type=None):
    name=Path(name).name
    if _bucket():
        _client().put_object(Bucket=_bucket(),Key=_key(name),Body=data,ContentType=content_type or "application/octet-stream")
    else: (media_dir()/name).write_bytes(data)
    return name
def get(name):
    name=Path(name).name
    if _bucket():
        try: return _client().get_object(Bucket=_bucket(),Key=_key(name))["Body"].read()
        except Exception as e:
            code=str(getattr(e,"response",{}).get("Error",{}).get("Code","")) if hasattr(e,"response") else ""
            if code in ("NoSuchKey","404","NotFound"): raise FileNotFoundError(name) from e
            raise
    p=media_dir()/name
    if not p.exists(): raise FileNotFoundError(name)
    return p.read_bytes()
def exists(name):
    name=Path(name).name
    if _bucket():
        try: _client().head_object(Bucket=_bucket(),Key=_key(name)); return True
        except Exception: return False
    return (media_dir()/name).exists()
def delete(name):
    name=Path(name).name
    if _bucket(): _client().delete_object(Bucket=_bucket(),Key=_key(name))
    else:
        p=media_dir()/name
        if p.exists(): p.unlink()
def status(): return {"object_storage":backend_name(),"bucket_configured":bool(_bucket())}
