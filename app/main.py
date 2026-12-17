import asyncio
import logging
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse, Response

from . import instagram, uploads
from .config import DEV_SECRET, get_settings
from .db import SessionLocal, engine
from .migrations import upgrade
from .resale.base import ResaleError
from .routers import ad_stats, analytics, auth, carpool, chat, club_admin, clubs, detail_admin, drops, experiences_admin, fan, master, photos, pickup_admin, ranking, resale, resale_admin, sponsor, terms, vitrines_map
from .seed import seed

logging.basicConfig(level=logging.INFO)


def _sync_instagram() -> None:
    from sqlalchemy import select

    from . import models as m

    with SessionLocal() as db:
        # Um ambiente por vez: a falha de um (hashtag sem posts, limite da Meta) não impede os outros.
        for slug in instagram.synced_slugs():
            artist = db.scalar(select(m.Artist).where(m.Artist.slug == slug))
            if not artist:
                continue
            try:
                r = instagram.sync(db, artist)
            except Exception:  # noqa: BLE001
                db.rollback()
                logging.getLogger("superfas.instagram").exception("Falha na conferência do Instagram (%s)", slug)
                continue
            logging.getLogger("superfas.instagram").info("Instagram %s: %d posts lidos, %d novos compartilhamentos", slug, r.found, r.verified)


async def _instagram_loop() -> None:
    """Confere a hashtag de tempos em tempos (a API só devolve as últimas 24 horas, então não pode ficar muito espaçado)."""
    while True:
        try:
            await asyncio.to_thread(_sync_instagram)
        except Exception:  # noqa: BLE001
            logging.getLogger("superfas.instagram").exception("Falha na conferência do Instagram")
        await asyncio.sleep(max(5, get_settings().instagram_sync_minutes) * 60)


@asynccontextmanager
async def lifespan(_: FastAPI):
    s = get_settings()
    if not s.database_url.startswith("sqlite") and (s.jwt_secret == DEV_SECRET or len(s.jwt_secret) < 32):
        raise RuntimeError("Defina JWT_SECRET (32+ caracteres) antes de subir com Postgres.")
    # Cria/atualiza as tabelas e converte dados antigos (ver migrations.py).
    # Na Vercel isso fica fora da subida (RUN_MIGRATIONS_ON_STARTUP=false): rode `python -m scripts.migrate` a cada deploy.
    if s.run_migrations_on_startup:
        upgrade(engine)
        with SessionLocal() as db:
            seed(db)
    task = asyncio.create_task(_instagram_loop()) if instagram.enabled() else None
    yield
    if task:
        task.cancel()


settings = get_settings()
app = FastAPI(
    title="Super Fãs API",
    version="0.1.0",
    description="API dos fã clubes. Faça login em /auth/login e use o token no botão Authorize.",
    root_path=settings.root_path,
    lifespan=lifespan,
)

@app.exception_handler(ResaleError)
async def resale_error_handler(request: Request, exc: ResaleError):
    """Erros da revenda levam `detail` (português) e `code` (máquina) para o front decidir a mensagem e a ação."""
    return JSONResponse(status_code=exc.status_code, content={"detail": exc.detail, "code": exc.code})


for r in (auth.router, fan.router, clubs.router, club_admin.router, analytics.router, ad_stats.router, carpool.router, detail_admin.router, experiences_admin.router, drops.router, photos.router, ranking.router, pickup_admin.router, master.router, sponsor.router, resale.router, resale_admin.router, vitrines_map.router, chat.router, terms.router):
    app.include_router(r)

if not uploads.use_bucket():
    try:
        Path(settings.upload_dir).mkdir(parents=True, exist_ok=True)
    except OSError:  # disco somente leitura (ex.: Vercel sem bucket): as rotas de upload é que vão falhar, não a subida
        logging.getLogger("superfas").warning("Não foi possível criar %s", settings.upload_dir)


THUMB_WIDTHS = (96, 256, 720, 1080)  # avatar pequeno, avatar grande, foto do feed, cartaz


def _thumb(folder: Path, path: Path, width: int) -> Path:
    """Versão reduzida da foto (JPEG, largura `width`), guardada em .thumbs para não refazer. Se algo falhar, devolve o original."""
    out = folder / ".thumbs" / str(width) / (path.stem + ".jpg")
    try:
        if out.is_file() and out.stat().st_mtime >= path.stat().st_mtime:
            return out
        from PIL import Image, ImageOps

        with Image.open(path) as im:
            im = ImageOps.exif_transpose(im)
            if im.width <= width:
                return path
            im = im.convert("RGB")
            im.thumbnail((width, width * 4), Image.LANCZOS)
            out.parent.mkdir(parents=True, exist_ok=True)
            tmp = out.with_suffix(".tmp")
            im.save(tmp, "JPEG", quality=80, optimize=True, progressive=True)
            tmp.replace(out)
        return out
    except Exception:
        return path


@app.get("/uploads/{name}", include_in_schema=False)
def uploaded_file(name: str, w: int | None = None):
    """Entrega as fotos enviadas. É uma rota comum (e não um StaticFiles montado) porque o StaticFiles dá 404
    quando a API roda atrás de um prefixo (ROOT_PATH=/api), que é como ela sobe no servidor.
    Com `?w=96|256|720|1080` entrega a foto reduzida (o avatar de 32 px não precisa baixar a foto de 1 MB)."""
    got = uploads.fetch(name, w if w in THUMB_WIDTHS else None)
    if got:
        return Response(got[0], media_type=got[1], headers={"Cache-Control": "public, max-age=31536000, immutable"})
    folder = Path(settings.upload_dir).resolve()
    path = (folder / name).resolve()
    if path.parent != folder or name.startswith(".") or not path.is_file():
        raise HTTPException(404)
    if w in THUMB_WIDTHS and path.suffix.lower() in (".jpg", ".jpeg", ".png", ".webp"):
        path = _thumb(folder, path, w)
    return FileResponse(path)


@app.get("/health", tags=["Sistema"])
def health():
    return {"ok": True}
