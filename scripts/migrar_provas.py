"""Copia as provas dos ingressos (pasta privada em disco) para o bucket, CIFRADAS, no mesmo formato que o app grava.

Uso (com as variáveis do app no ambiente: PRIVATE_S3_BUCKET, UPLOADS_AWS_*, RESALE_PII_KEY, RESALE_PEPPER, JWT_SECRET):

    python -m scripts.migrar_provas <pasta-com-as-provas>            # só mostra o que faria
    python -m scripts.migrar_provas <pasta-com-as-provas> --apply    # envia

Não apaga nada da pasta de origem. Rodar de novo é seguro (sobrescreve a mesma chave com o mesmo conteúdo).
"""

import sys
from pathlib import Path

from app.config import get_settings
from app.resale import private_uploads
from app.resale.base import encrypt_bytes
from app import uploads


def main() -> int:
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    apply = "--apply" in sys.argv
    if len(args) != 1 or not Path(args[0]).is_dir():
        print(__doc__)
        return 2
    if not private_uploads.use_bucket():
        print("Defina PRIVATE_S3_BUCKET: sem ele o app guarda as provas em disco.")
        return 2
    s = get_settings()
    files = sorted(p for p in Path(args[0]).iterdir() if p.is_file())
    print(f"{len(files)} arquivo(s) em {args[0]} -> s3://<bucket>/{s.private_s3_prefix}  ({'ENVIANDO' if apply else 'simulação'})")
    for p in files:
        data = p.read_bytes()
        if not private_uploads.sniff(data):
            print(f"  ignorado (tipo desconhecido): {p.name}")
            continue
        if apply:
            uploads.client().put_object(
                Bucket=s.private_s3_bucket, Key=private_uploads._key(p.name), Body=encrypt_bytes(data), ContentType="application/octet-stream",
            )
            # confere: lê de volta pelo mesmo caminho que o app usa e compara.
            assert private_uploads.read_proof(p.name) == data, f"conferência falhou: {p.name}"
        print(f"  {'ok' if apply else 'iria enviar'}: {p.name} ({len(data)} bytes)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
