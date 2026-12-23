import os
import json
import time
import hmac
import threading
import zipfile
from io import BytesIO
from datetime import date, datetime, timedelta
from typing import Any

import httpx
from dotenv import load_dotenv
from mcp.server import MCPServer
from fitparse import FitFile
import uvicorn

load_dotenv()

API_KEY = os.getenv("GARMIN_PERSONAL_API_KEY")
BASE_URL = "https://personal.connectapi.garmin.com"
TOKEN_URL = (
    f"{BASE_URL}/personalapitoken-service/"
    "personal-api/personal-api-key/token"
)
TOKEN_PROXY_URL = os.getenv("GARMIN_TOKEN_PROXY_URL")
TOKEN_PROXY_SECRET = os.getenv("GARMIN_TOKEN_PROXY_SECRET")

mcp = MCPServer("Garmin Connect")

_cached_token = None
_token_created_at = 0.0
TOKEN_TTL_SECONDS = 23 * 60 * 60
HTTP_TIMEOUT = 90.0


def _json(data: Any) -> str:
    return json.dumps(data, ensure_ascii=False, indent=2, default=str)


def _date_range(start_date: str | None, end_date: str | None,
                default_days: int = 7, max_days: int = 366) -> tuple[date, date]:
    end = date.fromisoformat(end_date) if end_date else date.today()
    start = date.fromisoformat(start_date) if start_date else end - timedelta(days=default_days - 1)
    if start > end:
        raise ValueError("start_date não pode ser posterior a end_date.")
    if (end - start).days + 1 > max_days:
        raise ValueError(f"O período máximo permitido é de {max_days} dias.")
    return start, end


def _date_strings(start_date: str | None, end_date: str | None,
                  default_days: int = 7, max_days: int = 366) -> tuple[str, str]:
    start, end = _date_range(start_date, end_date, default_days, max_days)
    return start.isoformat(), end.isoformat()


def get_garmin_token() -> str:
    global _cached_token, _token_created_at

    if not API_KEY:
        raise RuntimeError(
            "GARMIN_PERSONAL_API_KEY não encontrada. Verifique o arquivo .env."
        )

    if _cached_token and time.time() - _token_created_at < TOKEN_TTL_SECONDS:
        return _cached_token

    with httpx.Client(timeout=HTTP_TIMEOUT) as client:
        if TOKEN_PROXY_URL and TOKEN_PROXY_SECRET:
            response = client.post(
                TOKEN_PROXY_URL,
                headers={"X-Proxy-Secret": TOKEN_PROXY_SECRET},
        )
        else:
            response = client.post(
                TOKEN_URL,
                headers={"Authorization": f"ApiKey {API_KEY}"}
            )
        response.raise_for_status()
        token = response.text.strip()

    if not token:
        raise RuntimeError("Garmin retornou um token vazio.")

    _cached_token = token
    _token_created_at = time.time()
    return token


# Garmin's Personal API rate-limits bursts (HTTP 429). One daily-health
# call fans out to 8 endpoints per day, and several clients asking in the
# same morning used to exhaust the budget. Serialize every Garmin request
# behind one lock, space them out, retry 429/5xx with backoff, and cache
# successful JSON responses: 10 min for ranges touching today, 6 h for
# fully past ranges. Errors are never cached.
_garmin_lock = threading.Lock()
_last_request_at = 0.0
MIN_REQUEST_INTERVAL = 0.4
RETRY_WAITS = (5, 15, 45)
_response_cache: dict[str, tuple[float, Any]] = {}


def _cache_ttl(path: str, params: dict | None) -> float:
    today = date.today().isoformat()
    dates = [str(v) for v in (params or {}).values() if isinstance(v, str)]
    dates += [part for part in path.split("/") if len(part) == 10 and part[4] == "-"]
    if dates and max(dates) < today:
        return 6 * 60 * 60
    return 10 * 60


def _garmin_request(method: str, path: str, params: dict | None = None,
                    json_body: Any = None) -> httpx.Response:
    global _last_request_at, _cached_token, _token_created_at
    with _garmin_lock:
        for attempt in range(len(RETRY_WAITS) + 1):
            wait = MIN_REQUEST_INTERVAL - (time.time() - _last_request_at)
            if wait > 0:
                time.sleep(wait)
            token = get_garmin_token()
            with httpx.Client(timeout=HTTP_TIMEOUT) as client:
                response = client.request(
                    method,
                    f"{BASE_URL}{path}",
                    headers={
                        "Authorization": f"Bearer {token}",
                        "Accept": "application/json",
                    },
                    params=params,
                    json=json_body,
                )
            _last_request_at = time.time()
            if response.status_code == 401 and attempt == 0:
                # Stale cached token: drop it and retry once with a fresh one.
                _cached_token = None
                _token_created_at = 0.0
                continue
            if response.status_code == 429 or response.status_code >= 500:
                if attempt < len(RETRY_WAITS):
                    retry_after = response.headers.get("Retry-After", "")
                    delay = RETRY_WAITS[attempt]
                    if retry_after.isdigit():
                        delay = min(max(int(retry_after), delay), 60)
                    time.sleep(delay)
                    continue
            response.raise_for_status()
            return response
    raise RuntimeError("Garmin request failed after retries.")


def garmin_get(path: str, params: dict | None = None) -> Any:
    key = json.dumps([path, params], sort_keys=True)
    cached = _response_cache.get(key)
    if cached and time.time() - cached[0] < _cache_ttl(path, params):
        return cached[1]
    response = _garmin_request("GET", path, params=params)
    if not response.content:
        return None
    data = response.json()
    _response_cache[key] = (time.time(), data)
    return data


def garmin_get_bytes(path: str) -> bytes:
    return _garmin_request("GET", path).content


def _as_list(payload: Any) -> list:
    if isinstance(payload, list):
        return payload
    if isinstance(payload, dict):
        for key in ("data", "items", "activities", "dailySummaries"):
            value = payload.get(key)
            if isinstance(value, list):
                return value
    return []


def _fit_value(value: Any) -> Any:
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    if isinstance(value, bytes):
        return value.hex()
    if isinstance(value, (str, int, float, bool)) or value is None:
        return value
    if isinstance(value, (list, tuple)):
        return [_fit_value(v) for v in value]
    return str(value)


def _fit_messages(fit_bytes: bytes) -> dict:
    with zipfile.ZipFile(BytesIO(fit_bytes)) as archive:
        fit_names = [name for name in archive.namelist() if name.lower().endswith(".fit")]
        if not fit_names:
            raise RuntimeError("O ZIP baixado não contém um arquivo FIT.")
        fit_content = archive.read(fit_names[0])

    fit_file = FitFile(BytesIO(fit_content))
    output: dict[str, list] = {}
    for message in fit_file.get_messages():
        message_name = message.name
        values = {}
        for field in message:
            values[field.name] = _fit_value(field.value)
        output.setdefault(message_name, []).append(values)
    return output


@mcp.tool()
def ping() -> str:
    """Verifica se o servidor MCP está ativo e se a autenticação Garmin funciona."""
    try:
        get_garmin_token()
        return "Garmin MCP ativo; autenticação Garmin concluída."
    except Exception as exc:
        return f"Servidor MCP ativo, mas houve erro na autenticação Garmin: {type(exc).__name__}: {exc}"


@mcp.tool()
def get_recent_activities(limit: int = 10) -> str:
    """Lista as atividades mais recentes, com modalidade, data, distância, duração e FC."""
    if not 1 <= limit <= 50:
        return "Erro: limit deve estar entre 1 e 50."
    data = garmin_get(
        "/activitylist-service/activities/search/activities",
        params={"start": 0, "limit": limit}
    )
    return _json(_as_list(data))


@mcp.tool()
def search_activities(start_date: str | None = None,
                      end_date: str | None = None,
                      limit: int = 1000) -> str:
    """
    Busca atividades em um intervalo de datas (AAAA-MM-DD).
    Sem datas, consulta os últimos 7 dias. Percorre páginas da Garmin até
    alcançar o início do período ou o limite de segurança de 5000 atividades.
    """
    start, end = _date_strings(start_date, end_date, default_days=7, max_days=366)
    if not 1 <= limit <= 5000:
        return "Erro: limit deve estar entre 1 e 5000."

    selected = []
    scanned = 0
    page_size = 100
    reached_start = False
    while scanned < limit and not reached_start:
        requested = min(page_size, limit - scanned)
        page = _as_list(garmin_get(
            "/activitylist-service/activities/search/activities",
            params={"start": scanned, "limit": requested}
        ))
        if not page:
            break
        scanned += len(page)
        for item in page:
            local_date = (item.get("startTimeLocal") or "")[:10]
            if local_date and local_date < start:
                reached_start = True
                break
            if local_date and start <= local_date <= end:
                selected.append(item)
        if len(page) < requested:
            break

    return _json({
        "periodo": {"inicio": start, "fim": end},
        "quantidade": len(selected),
        "atividades": selected,
        "paginacao": {
            "atividades_percorridas": scanned,
            "limite_de_busca": limit,
            "inicio_do_periodo_alcancado": reached_start,
            "pode_haver_mais_resultados": scanned >= limit and not reached_start
        }
    })

@mcp.tool()
def get_activity_details(activity_id: str) -> str:
    """Retorna os detalhes completos de uma atividade, incluindo summaryDTO e splitSummaries."""
    if not activity_id.isdigit():
        return "Erro: activity_id deve conter apenas números."
    data = garmin_get(f"/activity-service/activity/{activity_id}")
    return _json(data)


@mcp.tool()
def get_activity_fit_data(activity_id: str,
                          include_records: bool = True,
                          max_records: int = 5000,
                          record_offset: int = 0) -> str:
    """
    Baixa e decodifica o FIT original de uma atividade.
    Mantém todas as mensagens FIT reconhecidas e não reconhecidas pelo parser.
    Para registros por segundo, use record_offset e max_records para paginar;
    a resposta informa total e próximo offset quando houver mais registros.
    """
    if not activity_id.isdigit():
        return "Erro: activity_id deve conter apenas números."
    if not 1 <= max_records <= 20000:
        return "Erro: max_records deve estar entre 1 e 20000."
    if record_offset < 0:
        return "Erro: record_offset não pode ser negativo."

    fit_data = _fit_messages(
        garmin_get_bytes(f"/download-service/files/activity/{activity_id}")
    )
    total_records = len(fit_data.get("record", []))
    next_offset = None
    if include_records:
        records = fit_data.get("record", [])
        page = records[record_offset:record_offset + max_records]
        fit_data["record"] = page
        if record_offset + len(page) < total_records:
            next_offset = record_offset + len(page)
    else:
        fit_data.pop("record", None)

    return _json({
        "activity_id": activity_id,
        "mensagens_fit": fit_data,
        "paginacao_records": {
            "incluidos": include_records,
            "total_records": total_records,
            "record_offset": record_offset if include_records else None,
            "records_retornados": len(fit_data.get("record", [])) if include_records else 0,
            "proximo_record_offset": next_offset
        }
    })

@mcp.tool()
def get_daily_health_history(start_date: str | None = None,
                             end_date: str | None = None) -> str:
    """
    Consulta histórico diário Garmin: resumo, passos, estresse, Body Battery,
    frequência cardíaca diária, HRV, sono e SpO2. Sem datas, últimos 7 dias.
    Os dados são retornados como fornecidos pela Garmin, sem criar métricas.
    """
    start, end = _date_range(start_date, end_date, default_days=7, max_days=31)
    days = []
    current = start
    while current <= end:
        day = current.isoformat()
        day_data = {"data": day, "erros": {}}
        endpoints = {
            "resumo_diario": (
                f"/usersummary-service/v2/dailysummaries",
                {"startDate": day, "endDate": day}
            ),
            "sono": ("/sleep-service/sleep/dailySleep", {"date": day}),
            "body_battery": (
                "/wellness-service/wellness/bodyBattery/reports/daily",
                {"startDate": day, "endDate": day}
            ),
            "estresse": (
                f"/usersummary-service/stats/stress/daily/{day}/{day}", None
            ),
            "passos": (
                f"/usersummary-service/stats/steps/daily/{day}/{day}", None
            ),
            "hrv": (f"/hrv-service/hrv/{day}", None),
            "frequencia_cardiaca": (
                "/wellness-service/wellness/dailyHeartRate", {"date": day}
            ),
            "spo2": (
                f"/wellness-service/wellness/daily/spo2acclimation/{day}", None
            )
        }
        for label, (path, params) in endpoints.items():
            try:
                day_data[label] = garmin_get(path, params=params)
            except Exception as exc:
                day_data["erros"][label] = f"{type(exc).__name__}: {exc}"
        days.append(day_data)
        current += timedelta(days=1)
    return _json({
        "periodo": {"inicio": start.isoformat(), "fim": end.isoformat()},
        "dias": days
    })



@mcp.tool()
def get_garmin_coach_week(calendar_date: str | None = None,
                          first_day_of_week: str = "monday") -> str:
    """
    Consulta a programação semanal disponibilizada pelo Garmin Coach.
    Retorna os planos ativos e os treinos programados na janela que a Garmin
    disponibilizar para a data informada. Sem data, usa hoje.
    Inclui metadados do plano e resumos dos treinos; não cria nem altera treinos.
    """
    target_date = date.fromisoformat(calendar_date) if calendar_date else date.today()
    if first_day_of_week not in ("monday", "sunday"):
        return "Erro: first_day_of_week deve ser 'monday' ou 'sunday'."

    query = {
        "query": (
            f'query{{trainingPlanScalar(calendarDate:"{target_date.isoformat()}", '
            f'lang:"en-US", firstDayOfWeek:"{first_day_of_week}")}}'
        )
    }
    payload = _garmin_request(
        "POST", "/graphql-gateway/graphql", json_body=query
    ).json()

    if payload.get("errors"):
        return _json({
            "erro": "Garmin retornou erros na consulta do Garmin Coach.",
            "detalhes": payload["errors"],
        })

    data = payload.get("data") or {}
    plans = data.get("trainingPlanScalar")
    if plans is None:
        return _json({
            "data_disponivel": False,
            "mensagem": "A Garmin não retornou dados do Garmin Coach para esta data.",
            "resposta": payload,
        })

    return _json({
        "data_referencia": target_date.isoformat(),
        "primeiro_dia_da_semana": first_day_of_week,
        "planos": plans,
    })

@mcp.tool()
def get_vo2_max_history(start_date: str | None = None,
                        end_date: str | None = None) -> str:
    """Consulta o histórico oficial de VO2 máximo disponibilizado pela Garmin."""
    start, end = _date_strings(start_date, end_date, default_days=90, max_days=3660)
    data = garmin_get(f"/metrics-service/metrics/maxmet/daily/{start}/{end}")
    return _json(data)


@mcp.tool()
def get_heart_rate_zones() -> str:
    """Retorna as zonas cardíacas configuradas no Garmin Connect, sem recalculá-las."""
    return _json(garmin_get("/biometric-service/heartRateZones/v2"))


@mcp.tool()
def get_activity_types() -> str:
    """Lista os tipos de atividade reconhecidos pela Garmin Connect."""
    return _json(garmin_get("/activity-service/activity/activityTypes/simple"))

# --- Optional workout writing (unofficial) ---------------------------------
# The Garmin Personal API is read-only. Creating/scheduling/pushing workouts
# is only possible through the account login used by the Garmin Connect app,
# via the community `garminconnect` library. This is OFF unless the operator
# sets GARMIN_EMAIL and GARMIN_PASSWORD on their own instance. Credentials
# belong in secret env vars, never in this repository. Unofficial endpoints
# can change without notice and are outside Garmin's official API terms.
_workout_client = None
_workout_lock = threading.Lock()


def _get_workout_client():
    global _workout_client
    email = os.getenv("GARMIN_EMAIL")
    password = os.getenv("GARMIN_PASSWORD")
    if not email or not password:
        raise RuntimeError(
            "Escrita de treinos desativada: defina GARMIN_EMAIL e "
            "GARMIN_PASSWORD nas variáveis secretas da sua instância."
        )
    with _workout_lock:
        if _workout_client is None:
            from garminconnect import Garmin

            client = Garmin(email, password)
            client.login(tokenstore=os.getenv("GARMIN_TOKENSTORE", "/tmp/garmin-tokens"))
            _workout_client = client
        return _workout_client


@mcp.tool()
def create_running_workout(name: str,
                           warmup_minutes: float = 5,
                           repeat: int = 1,
                           work_minutes: float = 20,
                           hr_low: int | None = None,
                           hr_high: int | None = None,
                           recovery_minutes: float = 2,
                           cooldown_minutes: float = 5) -> str:
    """
    Cria um treino estruturado de corrida na biblioteca do Garmin Connect
    (requer GARMIN_EMAIL/GARMIN_PASSWORD na instância). Estrutura: aquecimento,
    `repeat` x (trabalho com alvo opcional de FC hr_low-hr_high + recuperação),
    desaquecimento. Retorna o workoutId; use schedule_workout para agendar e
    push_workout_to_device para enviar ao relógio.
    """
    from garminconnect.workout import (
        RunningWorkout,
        WorkoutSegment,
        create_cooldown_step,
        create_interval_step,
        create_repeat_group,
        create_warmup_step,
    )

    steps = []
    order = 1
    if warmup_minutes > 0:
        steps.append(create_warmup_step(warmup_minutes * 60, order))
        order += 1
    target = None
    if hr_low and hr_high:
        target = {"workoutTargetTypeId": 4, "workoutTargetTypeKey": "heart.rate.zone"}
    work = create_interval_step(
        work_minutes * 60, order,
        target_type=target,
        target_value_one=float(hr_low) if hr_low else None,
        target_value_two=float(hr_high) if hr_high else None,
    )
    if repeat > 1:
        recovery = create_interval_step(recovery_minutes * 60, order + 1)
        steps.append(create_repeat_group(repeat, [work, recovery], order))
        order += 1
    else:
        steps.append(work)
        order += 1
    if cooldown_minutes > 0:
        steps.append(create_cooldown_step(cooldown_minutes * 60, order))

    workout = RunningWorkout(
        workoutName=name,
        estimatedDurationInSecs=int(
            (warmup_minutes + repeat * (work_minutes + recovery_minutes)
             + cooldown_minutes) * 60
        ),
        workoutSegments=[WorkoutSegment(
            segmentOrder=1,
            sportType={"sportTypeId": 1, "sportTypeKey": "running", "displayOrder": 1},
            workoutSteps=steps,
        )],
    )
    result = _get_workout_client().upload_running_workout(workout)
    return _json(result)


@mcp.tool()
def list_workouts(limit: int = 20) -> str:
    """Lista treinos da biblioteca do Garmin Connect (requer login da conta)."""
    return _json(_get_workout_client().get_workouts(0, limit))


@mcp.tool()
def schedule_workout(workout_id: str, date_str: str) -> str:
    """Agenda um treino existente no calendário Garmin (data AAAA-MM-DD)."""
    date.fromisoformat(date_str)
    return _json(_get_workout_client().schedule_workout(workout_id, date_str))


@mcp.tool()
def push_workout_to_device(workout_id: str) -> str:
    """Envia um treino existente direto ao relógio principal da conta."""
    client = _get_workout_client()
    device = client.get_primary_training_device() or {}
    device_id = device.get("deviceId") or device.get("id")
    return _json(client.push_workout_to_device(workout_id, device_id))


@mcp.tool()
def delete_workout(workout_id: str) -> str:
    """Exclui um treino da biblioteca do Garmin Connect."""
    return _json(_get_workout_client().delete_workout(workout_id))

class BearerAuthMiddleware:
    """Protect every MCP HTTP request with one server-side bearer token."""

    def __init__(self, app, expected_token: str):
        self.app = app
        self.expected_token = expected_token

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        authorization = next(
            (value.decode("latin-1") for key, value in scope.get("headers", [])
             if key.lower() == b"authorization"),
            "",
        )
        scheme, _, supplied_token = authorization.partition(" ")
        valid = (
            scheme.lower() == "bearer"
            and bool(supplied_token)
            and hmac.compare_digest(supplied_token, self.expected_token)
        )
        if not valid:
            body = b'{"error":"Unauthorized"}'
            await send({
                "type": "http.response.start",
                "status": 401,
                "headers": [
                    (b"content-type", b"application/json"),
                    (b"content-length", str(len(body)).encode("ascii")),
                    (b"www-authenticate", b"Bearer"),
                ],
            })
            await send({"type": "http.response.body", "body": body})
            return

        await self.app(scope, receive, send)


if __name__ == "__main__":
    host = os.getenv("MCP_HOST", "0.0.0.0")
    port = int(os.getenv("PORT", os.getenv("MCP_PORT", "8000")))
    access_token = os.getenv("MCP_ACCESS_TOKEN", "").strip()
    if len(access_token) < 32:
        raise RuntimeError(
            "Configure MCP_ACCESS_TOKEN com um segredo aleatório de pelo menos 32 caracteres."
        )

    app = BearerAuthMiddleware(
        mcp.streamable_http_app(host=host),
        expected_token=access_token,
    )
    uvicorn.run(app, host=host, port=port)
