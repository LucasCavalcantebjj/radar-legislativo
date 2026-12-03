import logging
import threading

from fastapi import FastAPI, Header, HTTPException
from fastapi.responses import JSONResponse

from radar import config, load, pipeline

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
logger = logging.getLogger(__name__)
app = FastAPI()
_lock_execucao = threading.Lock()


@app.post("/run")
def run(x_runner_secret: str = Header(default="")) -> JSONResponse:
    if not config.RUNNER_SECRET or x_runner_secret != config.RUNNER_SECRET:
        raise HTTPException(status_code=401, detail="segredo invalido")

    if not _lock_execucao.acquire(blocking=False):
        return JSONResponse(status_code=409, content={"status": "ocupado"})

    try:
        engine = load.criar_engine(config.DATABASE_URL)
        try:
            resumo = pipeline.executar_incremental(engine)
        except Exception:
            logger.exception("Falha ao executar o pipeline incremental")
            return JSONResponse(
                status_code=500,
                content={"status": "erro", "erro": "falha ao executar o pipeline, veja os logs do runner"},
            )
        finally:
            engine.dispose()
    finally:
        _lock_execucao.release()

    return JSONResponse(status_code=200, content={"status": "sucesso", "resumo": resumo})
