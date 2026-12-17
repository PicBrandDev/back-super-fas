"""Provas dos ingressos no S3: o arquivo sobe cifrado (o bucket pode ter leitura pública) e volta idêntico."""

import asyncio
import io

import pytest
from botocore.exceptions import ClientError
from fastapi import UploadFile

from app.config import get_settings
from app.resale import private_uploads
from app.resale.base import ResaleError

PNG = b"\x89PNG\r\n\x1a\n" + b"conteudo-secreto-da-prova" * 20


class FakeS3:
    def __init__(self):
        self.objs: dict[str, bytes] = {}

    def put_object(self, Bucket, Key, Body, ContentType):  # noqa: N803
        assert Bucket == "bucket-teste" and ContentType == "application/octet-stream"
        self.objs[Key] = Body

    def get_object(self, Bucket, Key):  # noqa: N803
        if Key not in self.objs:
            raise ClientError({"Error": {"Code": "NoSuchKey"}}, "GetObject")
        return {"Body": io.BytesIO(self.objs[Key])}

    def delete_object(self, Bucket, Key):  # noqa: N803
        self.objs.pop(Key, None)


@pytest.fixture
def fake_s3(monkeypatch):
    fake = FakeS3()
    monkeypatch.setattr(get_settings(), "private_s3_bucket", "bucket-teste")
    monkeypatch.setattr(private_uploads.uploads, "client", lambda: fake)
    return fake


def test_prova_sobe_cifrada_e_volta_igual(fake_s3):
    up = UploadFile(file=io.BytesIO(PNG), filename="prova.png")
    name, mime, sha = asyncio.run(private_uploads.save_proof(up))
    assert mime == "image/png" and name.endswith(".png")
    stored = fake_s3.objs[f"private/{name}"]
    assert b"conteudo-secreto" not in stored and not stored.startswith(b"\x89PNG")  # nada legível no bucket
    assert private_uploads.read_proof(name) == PNG


def test_prova_apagar_e_inexistente(fake_s3):
    up = UploadFile(file=io.BytesIO(PNG), filename="prova.png")
    name, _, _ = asyncio.run(private_uploads.save_proof(up))
    private_uploads.delete_proof(name)
    assert fake_s3.objs == {}
    with pytest.raises(ResaleError) as e:
        private_uploads.read_proof(name)
    assert e.value.status_code == 404
    private_uploads.delete_proof(name)  # apagar de novo não falha


def test_nome_com_pasta_nao_escapa_do_prefixo(fake_s3):
    fake_s3.objs["segredo.txt"] = b"x"
    with pytest.raises(ResaleError):
        private_uploads.read_proof("../segredo.txt")
