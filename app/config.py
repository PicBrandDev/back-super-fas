from functools import lru_cache

from pydantic import AliasChoices, Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

DEV_SECRET = "segredo-de-desenvolvimento-troque-em-producao"


class Settings(BaseSettings):
    """Configuração lida das variáveis de ambiente (ou de um arquivo .env)."""

    model_config = SettingsConfigDict(env_file=".env", extra="ignore", populate_by_name=True)

    # Ex.: postgresql+psycopg://superfas:senha@db:5432/superfas
    # Na Vercel o Neon entrega NEON_DATABASE_URL (com prefixo, para não colidir com as variáveis AWS_* do Photo Finder).
    database_url: str = Field("sqlite:///./superfas.db", validation_alias=AliasChoices("DATABASE_URL", "NEON_DATABASE_URL"))

    @field_validator("database_url")
    @classmethod
    def _driver_psycopg(cls, v: str) -> str:
        """Neon/Vercel entregam `postgres://` ou `postgresql://`; o SQLAlchemy precisa do driver psycopg 3 explícito."""
        for prefix in ("postgres://", "postgresql://"):
            if v.startswith(prefix):
                return "postgresql+psycopg://" + v[len(prefix):]
        return v

    # Segredo dos tokens de login. Precisa ser o MESMO no front (proxy.ts).
    jwt_secret: str = DEV_SECRET
    jwt_days: int = 7

    # Senha das contas de teste criadas na primeira subida. Vazio = gera uma aleatória e mostra no log.
    seed_password: str = ""

    # Prefixo quando a API fica atrás do Caddy em /api (para o /docs funcionar).
    root_path: str = ""

    # E-mail dos convites (dono de fã clube). Sem SMTP_HOST a API não envia e a tela mostra a senha provisória.
    smtp_host: str = ""
    smtp_port: int = 587
    smtp_user: str = ""
    smtp_password: str = ""
    smtp_from: str = ""  # ex.: Super Fãs <nao-responda@seudominio.com>

    # Photo Finder: reconhecimento facial com AWS Rekognition. Desligado por padrão.
    # As credenciais são as variáveis padrão da AWS (AWS_ACCESS_KEY_ID, AWS_SECRET_ACCESS_KEY).
    rekognition_enabled: bool = False
    aws_region: str = "us-east-1"
    # Chaves da AWS. Se vazias, o boto3 procura sozinho (variáveis de ambiente, ~/.aws/credentials ou o papel da máquina).
    aws_access_key_id: str = ""
    aws_secret_access_key: str = ""
    # Testes da roleta: com um número maior que 0 (ex.: 3), todo fã tem sempre pelo menos esse tanto de giros livres e, depois de
    # cada giro, o sistema repõe. 0 = desligado (os giros funcionam normalmente). Deixe em 0 em produção.
    fixed_spins: int = 0
    demo_photo_ticket: bool = False  # demonstração: todo fã ganha, sozinho, o ingresso com Photo Finder dos shows passados
    rekognition_threshold: float = 90.0  # semelhança mínima (0-100) para contar como a mesma pessoa
    # Fotos já indexadas fora do Super Fãs: uma coleção do Rekognition com as fotos num bucket do S3. Com as duas
    # variáveis abaixo preenchidas, o Photo Finder procura a selfie nessa coleção e devolve links temporários do S3.
    rekognition_collection_id: str = ""
    s3_bucket: str = ""
    s3_photo_prefix: str = "photos/original/"  # onde ficam as fotos no bucket
    s3_photo_suffix: str = ".jpg"
    presigned_url_expires_seconds: int = 3600  # por quanto tempo o link de cada foto vale

    # Ranking "Fã Super": confere no Instagram os posts com a hashtag (API Graph da Meta). Desligado por padrão.
    # Exige uma conta profissional do Instagram ligada a uma Página, um app da Meta com o recurso
    # "Instagram Public Content Access" aprovado e um token de acesso de longa duração.
    instagram_enabled: bool = False
    instagram_user_id: str = ""  # id da conta profissional do Instagram
    instagram_access_token: str = ""
    instagram_hashtag: str = "EuSouUmSuperFaDoVintage"  # hashtag do `instagram_artist`
    instagram_artist: str = "vintage-culture"  # ambiente que o ranking pontua
    # Outros ambientes que o ranking também pontua, separados por vírgula: "slug" ou "slug:Hashtag".
    # Sem hashtag vale "EuSouUmSuperFaDo" + o nome do artista sem espaços (Departamento -> EuSouUmSuperFaDoDepartamento).
    # Cada ambiente é uma hashtag consultada na Meta (a conta pode consultar até 30 hashtags diferentes por semana).
    instagram_more_artists: str = ""
    instagram_sync_minutes: int = 30  # de quanto em quanto tempo a API confere (o Instagram só devolve as últimas 24h)
    graph_api_version: str = "v21.0"

    # Endereço público do front, usado nos links dos e-mails.
    app_url: str = "http://localhost:3000"

    # Onde ficam as artes enviadas pelos patrocinadores.
    upload_dir: str = "./uploads"
    # Bucket S3 das fotos e artes enviadas (conta/chaves próprias, separadas do Photo Finder). Vazio = grava em upload_dir.
    uploads_s3_bucket: str = ""
    uploads_aws_region: str = "sa-east-1"
    uploads_aws_access_key_id: str = ""
    uploads_aws_secret_access_key: str = ""
    # Revenda de ingressos: chave (Fernet, base64 de 32 bytes) que cifra CPF, telefone e códigos dos ingressos; se vazia, deriva do
    # JWT_SECRET (troque em produção). O pepper separa o hash do CPF. Provas dos ingressos ficam fora do /uploads público.
    resale_pii_key: str = ""
    resale_pepper: str = ""
    resale_payment_provider: str = "fake"  # fake = pagamento simulado (desligue em produção quando houver gateway)
    # Caronas por show: o pagamento é simulado até haver um gateway (a tela avisa "Simulação"); taxa da plataforma em bps (100 = 1%).
    carpool_allow_fake_payment: bool = True
    carpool_fee_bps: int = 0
    resale_allow_fake_payment: bool = False  # fora do SQLite (servidor), o pagamento simulado só liga com esta chave explícita
    # Bucket S3 PRIVADO das provas dos ingressos (sem acesso público). Vazio = pasta privada em disco. Usa as credenciais UPLOADS_AWS_*.
    private_s3_bucket: str = ""  # pode ser o mesmo bucket dos uploads: as provas ficam sob o prefixo abaixo
    private_s3_prefix: str = "private/"
    # Sobe sem rodar upgrade()/seed(): na Vercel cada cold start seria lento. Rode `python -m scripts.migrate` a cada deploy.
    run_migrations_on_startup: bool = True
    # Segredo do Vercel Cron (Authorization: Bearer ...). Vazio = rota /internal/cron/* fechada.
    cron_secret: str = ""
    private_upload_dir: str = ""  # se vazio: a pasta "private" ao lado do upload_dir


@lru_cache
def get_settings() -> Settings:
    return Settings()
