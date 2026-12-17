"""Prova do ingresso: arquivo em pasta PRIVADA (fora do /uploads público), validado pelo conteúdo e servido só ao vendedor e ao admin."""

import hashlib
from pathlib import Path

from fastapi import UploadFile

from .. import uploads
from ..config import get_settings
from ..models import new_id
from .base import PROOF_MAX_BYTES, ResaleError, decrypt_bytes, encrypt_bytes

# assinatura (magic bytes) -> (tipo, extensão). Não confiamos no Content-Type enviado pelo navegador.
_SIGNATURES = [
    (b"\xff\xd8\xff", "image/jpeg", ".jpg"),
    (b"\x89PNG\r\n\x1a\n", "image/png", ".png"),
    (b"%PDF-", "application/pdf", ".pdf"),
]


def use_bucket() -> bool:
    return bool(get_settings().private_s3_bucket)


def _key(name: str) -> str:
    return f"{get_settings().private_s3_prefix}{Path(name).name}"


def private_dir() -> Path:
    s = get_settings()
    folder = Path(s.private_upload_dir) if s.private_upload_dir else Path(s.upload_dir).resolve().parent / "private"
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def sniff(data: bytes) -> tuple[str, str] | None:
    for sig, mime, ext in _SIGNATURES:
        if data.startswith(sig):
            return mime, ext
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp", ".webp"
    return None


async def save_proof(file: UploadFile | None) -> tuple[str, str, str]:
    """Grava a prova e devolve (nome do arquivo, mime, sha256). Aceita JPG, PNG, WebP e PDF de até 8 MB."""
    if not file or not file.filename:
        raise ResaleError("PROOF_REQUIRED", "Envie a prova do ingresso (foto, print ou PDF).")
    data = await file.read(PROOF_MAX_BYTES + 1)
    if len(data) > PROOF_MAX_BYTES:
        raise ResaleError("PROOF_TOO_BIG", "A prova pode ter no máximo 8 MB.")
    kind = sniff(data)
    if not kind:
        raise ResaleError("PROOF_TYPE", "Envie a prova em JPG, PNG, WebP ou PDF.")
    mime, ext = kind
    name = f"{new_id()}{ext}"
    if use_bucket():
        # O bucket pode ter leitura pública: o arquivo só vai para lá CIFRADO (Fernet, RESALE_PII_KEY).
        uploads.client().put_object(
            Bucket=get_settings().private_s3_bucket, Key=_key(name), Body=encrypt_bytes(data), ContentType="application/octet-stream",
        )
    else:
        (private_dir() / name).write_bytes(data)
    return name, mime, hashlib.sha256(data).hexdigest()


def delete_proof(name: str) -> None:
    """Apaga a prova (arquivo órfão ou substituído). Não falha se já não existir."""
    name = Path(name).name
    if use_bucket():
        uploads.client().delete_object(Bucket=get_settings().private_s3_bucket, Key=_key(name))
    else:
        (private_dir() / name).unlink(missing_ok=True)


def read_proof(name: str) -> bytes:
    """Conteúdo da prova; ResaleError 404 se não existir. Recusa nomes com pasta (path traversal)."""
    name = Path(name).name
    if use_bucket():
        from botocore.exceptions import ClientError

        try:
            body = uploads.client().get_object(Bucket=get_settings().private_s3_bucket, Key=_key(name))["Body"].read()
            return decrypt_bytes(body)
        except ClientError as exc:
            if exc.response.get("Error", {}).get("Code") in ("NoSuchKey", "404"):
                raise ResaleError("NOT_FOUND", "Arquivo não encontrado.", 404) from None
            raise
    return proof_path(name).read_bytes()


def proof_path(name: str) -> Path:
    """Caminho do arquivo; recusa nomes com pasta (path traversal)."""
    p = (private_dir() / Path(name).name).resolve()
    if p.parent != private_dir().resolve() or not p.is_file():
        raise ResaleError("NOT_FOUND", "Arquivo não encontrado.", 404)
    return p
