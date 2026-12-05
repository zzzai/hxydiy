"""Private Qiniu object storage for photographed settlement receipts."""
import inspect
import os
from urllib.parse import quote

import qiniu

from catalog import RuleError


def _settings():
    access = os.environ.get("QINIU_ACCESS_KEY", "").strip()
    secret = os.environ.get("QINIU_SECRET_KEY", "").strip()
    bucket = os.environ.get("QINIU_BUCKET", "").strip()
    domain = os.environ.get("QINIU_CDN_DOMAIN", "").strip().rstrip("/")
    if not (access and secret and bucket and domain):
        raise RuleError("小票图片存储尚未配置", 503)
    if not domain.startswith(("http://", "https://")):
        domain = "https://" + domain
    try:
        ttl = int(os.environ.get("QINIU_SIGNED_URL_TTL_SECONDS", "600"))
    except ValueError:
        ttl = 600
    return access, secret, bucket, domain, max(60, ttl)


def upload(object_key, content, content_type):
    access, secret, bucket, domain, _ = _settings()
    auth = qiniu.Auth(access, secret)
    token = auth.upload_token(bucket, object_key, 3600)
    kwargs = {}
    try:
        if "config" in inspect.signature(qiniu.put_data).parameters:
            kwargs["config"] = qiniu.Config(use_https=domain.startswith("https://"))
        _, info = qiniu.put_data(token, object_key, content, mime_type=content_type, **kwargs)
    except Exception as exc:
        raise RuleError("小票图片上传七牛失败，请稍后重试", 503) from exc
    if getattr(info, "status_code", None) != 200:
        raise RuleError("小票图片上传七牛失败，请稍后重试", 503)


def signed_url(object_key):
    access, secret, bucket, domain, ttl = _settings()
    auth = qiniu.Auth(access, secret)
    public_url = domain + "/" + quote(object_key, safe="/")
    try:
        return auth.private_download_url(public_url, expires=ttl)
    except Exception as exc:
        raise RuleError("小票图片链接生成失败", 503) from exc
