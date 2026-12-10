from pathlib import Path
import threading

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from .defaults import preset_payload
from .expressions import ModelError
from .model import SimulationConfig, prepare_scenario, random_exceedance, random_scenario, random_similar_profiles, simulate
from .verification import verify
from .preview import PreviewConfig, preview

app = FastAPI(title="Моделирование химического выброса", version="2.0.0")
workers = threading.BoundedSemaphore(2)


@app.get("/api/health")
def health():
    return {"status": "ok", "model": "assignment-system-4-and-table-1", "version": "2.0.0"}


@app.get("/api/presets")
def get_presets():
    return preset_payload()


def calculate(operation, *args):
    if not workers.acquire(blocking=False):
        raise HTTPException(503, "Заняты оба вычислительных потока. Повторите запрос позже.")
    try:
        return operation(*args)
    except ModelError as exc:
        raise HTTPException(422, str(exc)) from exc
    finally:
        workers.release()


@app.post("/api/simulate")
def simulate_endpoint(config: SimulationConfig):
    return calculate(simulate, config)


@app.post("/api/prepare-scenario")
def prepare_scenario_endpoint(config: SimulationConfig):
    return calculate(prepare_scenario, config)


@app.get("/api/random-scenario")
def random_scenario_endpoint():
    return calculate(random_scenario)


@app.post("/api/random-exceedance")
def random_exceedance_endpoint(config: SimulationConfig):
    return calculate(random_exceedance, config)


@app.post("/api/random-similar-profiles")
def random_similar_profiles_endpoint(config: SimulationConfig):
    return calculate(random_similar_profiles, config)


@app.get("/api/random-system4")
def random_system4_endpoint():
    return calculate(random_scenario, True)


@app.get("/api/random-system4-cubic")
def random_system4_cubic_endpoint():
    return calculate(random_scenario, True, True)


@app.post("/api/verify")
def verify_endpoint(config: SimulationConfig):
    return calculate(verify, config)


@app.post('/api/preview')
def preview_endpoint(config: PreviewConfig):
    return calculate(preview, config)


@app.get('/api/report/{kind}')
def report_file(kind: str):
    if kind not in {'docx', 'pdf'}:
        raise HTTPException(404, 'Неизвестный формат отчёта')
    path = Path(__file__).resolve().parent.parent / 'report' / ('Практическая_работа_2_Химический_выброс.' + kind)
    if not path.is_file(): raise HTTPException(404, 'Отчёт отсутствует в этой сборке')
    media = 'application/pdf' if kind == 'pdf' else 'application/vnd.openxmlformats-officedocument.wordprocessingml.document'
    return FileResponse(path, media_type=media, filename=path.name)


DIST = Path(__file__).resolve().parent.parent / "frontend" / "dist"
if DIST.exists():
    app.mount("/assets", StaticFiles(directory=DIST/"assets"), name="assets")

    @app.get("/")
    def index():
        return FileResponse(DIST/"index.html")
