import os
import json
import time
import hmac
import threading
import zipfile
from io import BytesIO
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo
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


def _today() -> date:
    """Today in the operator's timezone (GARMIN_TIMEZONE, default UTC)."""
    name = os.getenv("GARMIN_TIMEZONE", "UTC")
    try:
        return datetime.now(ZoneInfo(name)).date()
    except Exception:
        return datetime.now(timezone.utc).date()


def _json(data: Any) -> str:
    return json.dumps(data, ensure_ascii=False, indent=2, default=str)


def _date_range(start_date: str | None, end_date: str | None,
                default_days: int = 7, max_days: int = 366) -> tuple[date, date]:
    end = date.fromisoformat(end_date) if end_date else _today()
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
# behind one lock, space them out, fail fast on 429, and cache
# successful JSON responses: 10 min for ranges touching today, 6 h for
# fully past ranges. Errors are never cached.
_garmin_lock = threading.Lock()
_last_request_at = 0.0
MIN_REQUEST_INTERVAL = 0.4
# Garmin's Personal API allows about 5 requests per minute; a daily-health
# call alone fans out to 8 endpoints. Keep a sliding window of at most 4
# requests per 60 s so bursts stay under the limit instead of 429-ing.
RATE_LIMIT_REQUESTS = 4
RATE_LIMIT_WINDOW = 60.0
_request_times: list[float] = []
RETRY_WAITS = (5, 15, 45)
_response_cache: dict[str, tuple[float, Any]] = {}


def _cache_ttl(path: str, params: dict | None) -> float:
    today = _today().isoformat()
    dates = [str(v) for v in (params or {}).values() if isinstance(v, str)]
    dates += [part for part in path.split("/") if len(part) == 10 and part[4] == "-"]
    if dates and max(dates) < today:
        return 6 * 60 * 60
    return 10 * 60


def _garmin_request(method: str, path: str, params: dict | None = None,
                    json_body: Any = None) -> httpx.Response:
    """One Garmin request, serialized and spaced, failing fast.

    A 429 is returned immediately as a structured error instead of
    sleeping through long backoffs: holding the lock while waiting used
    to queue every other tool behind minutes of retries. A 5xx gets a
    single short retry, with the wait outside the lock.
    """
    global _last_request_at, _cached_token, _token_created_at
    for attempt in range(3):
        with _garmin_lock:
            now = time.time()
            _request_times[:] = [t for t in _request_times
                                 if now - t < RATE_LIMIT_WINDOW]
            if len(_request_times) >= RATE_LIMIT_REQUESTS:
                time.sleep(RATE_LIMIT_WINDOW - (now - _request_times[0]) + 0.5)
                now = time.time()
                _request_times[:] = [t for t in _request_times
                                     if now - t < RATE_LIMIT_WINDOW]
            wait = MIN_REQUEST_INTERVAL - (time.time() - _last_request_at)
            if wait > 0:
                time.sleep(wait)
            _request_times.append(time.time())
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
        if response.status_code >= 500 and attempt == 0:
            time.sleep(5)
            continue
        if response.status_code >= 400:
            raise RuntimeError(
                f"Garmin API {method} {path} -> HTTP "
                f"{response.status_code}: {response.text[:300]}")
        return response
    raise RuntimeError(
        f"Garmin API {method} {path} falhou após retries "
        "(limite de consultas ou erro do servidor).")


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
                          record_offset: int = 0,
                          summary: bool = True) -> str:
    """
    Baixa e decodifica o FIT original de uma atividade.
    Por padrão (summary=True) retorna só as mensagens de resumo
    (session, lap, activity, workout e afins) e a contagem das demais,
    para a resposta não ficar gigante. Com summary=False, mantém todas
    as mensagens; use record_offset/max_records para paginar os records.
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
    if summary:
        keep = {"session", "lap", "activity", "workout", "workout_step",
                "training_file", "file_id", "device_info", "zones_target",
                "sport", "event", "split", "split_summary"}
        counts = {name: len(msgs) for name, msgs in fit_data.items()}
        fit_data = {name: msgs for name, msgs in fit_data.items()
                    if name in keep}
        fit_data["_contagem_mensagens"] = counts
        total_records = counts.get("record", 0)
    else:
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
                             end_date: str | None = None,
                             full: bool = False) -> str:
    """
    Consulta histórico diário Garmin: resumo, passos, estresse, Body Battery,
    frequência cardíaca diária, HRV, sono e SpO2. Sem datas, últimos 7 dias.
    Os dados são retornados como fornecidos pela Garmin, sem criar métricas.
    Por padrão busca só o essencial (resumo, sono, Body Battery, HRV) para caber na cota de ~5 requisições/hora da Personal API; full=True busca todos os 8 blocos.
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
        if not full:
            endpoints = {k: endpoints[k] for k in
                         ("resumo_diario", "sono", "body_battery", "hrv")}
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
    target_date = date.fromisoformat(calendar_date) if calendar_date else _today()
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

@mcp.tool()
def get_scheduled_workouts(start_date: str, end_date: str) -> str:
    """
    Lista treinos agendados no calendário Garmin no período (AAAA-MM-DD),
    via Training API oficial. Inclui os agendados por este servidor; treinos
    do Garmin Coach podem ou não aparecer, conforme a Garmin expõe.
    """
    date.fromisoformat(start_date); date.fromisoformat(end_date)
    return _json(_official_request(
        "GET",
        "https://apis.garmin.com/training-api/schedule"
        f"?startDate={start_date}&endDate={end_date}"))


@mcp.tool()
def unschedule_workout(schedule_id: str) -> str:
    """Desagenda um treino do calendário sem excluir da biblioteca."""
    return _json(_official_request(
        "DELETE",
        f"https://apis.garmin.com/training-api/schedule/{schedule_id}"))


@mcp.tool()
def get_workout(workout_id: str) -> str:
    """Lê um treino da biblioteca pela Training API oficial."""
    return _json(_official_request(
        "GET", f"https://apis.garmin.com/training-api/workout/v2/{workout_id}"))


@mcp.tool()
def update_running_workout(workout_id: str, name: str,
                           warmup_minutes: float = 5, repeat: int = 1,
                           work_minutes: float = 20,
                           hr_low: int | None = None, hr_high: int | None = None,
                           recovery_minutes: float = 2,
                           cooldown_minutes: float = 5) -> str:
    """Substitui a estrutura de um treino existente (mesmos parâmetros da criação)."""
    current = _official_request(
        "GET", f"https://apis.garmin.com/training-api/workout/v2/{workout_id}")
    created = _official_create_running_workout(
        name, warmup_minutes, repeat, work_minutes, hr_low, hr_high,
        recovery_minutes, cooldown_minutes)
    temp_id = created.get("workoutId")
    created["workoutId"] = int(workout_id)
    created["ownerId"] = current.get("ownerId")
    try:
        return _json(_official_request(
            "PUT",
            f"https://apis.garmin.com/training-api/workout/v2/{workout_id}",
            created))
    finally:
        if temp_id and int(temp_id) != int(workout_id):
            _official_request(
                "DELETE",
                f"https://apis.garmin.com/training-api/workout/v2/{temp_id}")


@mcp.tool()
def get_user_permissions() -> str:
    """Permissões que o usuário concedeu ao app (ex.: WORKOUT_IMPORT)."""
    try:
        return _json(_official_request(
            "GET", "https://apis.garmin.com/partner-gateway/rest/user/permissions"))
    except Exception as exc:
        return _json({"erro": f"{type(exc).__name__}: {exc}"})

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
    if _official_configured():
        return _json(_official_create_running_workout(
            name, warmup_minutes, repeat, work_minutes, hr_low, hr_high,
            recovery_minutes, cooldown_minutes))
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
    if _official_configured():
        return _json(_official_request(
            "POST", "https://apis.garmin.com/training-api/schedule/",
            {"workoutId": int(workout_id), "date": date_str}))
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
    if _official_configured():
        return _json(_official_request(
            "DELETE",
            f"https://apis.garmin.com/training-api/workout/v2/{workout_id}"))
    return _json(_get_workout_client().delete_workout(workout_id))

# --- Official Training API (Garmin Connect Developer Program) ---------------
# Preferred workout-writing route: OAuth 2.0 + PKCE with the operator's own
# approved app. Configure GARMIN_CLIENT_ID, GARMIN_CLIENT_SECRET and, after
# authorizing once at /oauth/start, GARMIN_REFRESH_TOKEN as secret env vars.
# The user grants WORKOUT_IMPORT on Garmin's consent screen; no account
# password is ever stored. Refresh tokens rotate and last ~90 days; when one
# expires, authorize again at /oauth/start and update the env var.
import base64 as _base64
import hashlib as _hashlib
import secrets as _secrets
import urllib.parse as _urlparse

_oauth_pending: dict[str, str] = {}
_official_token: dict = {}


def _official_configured() -> bool:
    return bool(os.getenv("GARMIN_CLIENT_ID") and os.getenv("GARMIN_CLIENT_SECRET")
                and os.getenv("GARMIN_REFRESH_TOKEN"))


def _official_access_token() -> str:
    now = time.time()
    if _official_token.get("access_token") and _official_token.get("expires_at", 0) > now + 60:
        return _official_token["access_token"]
    client_id = os.getenv("GARMIN_CLIENT_ID")
    client_secret = os.getenv("GARMIN_CLIENT_SECRET")
    refresh = _official_token.get("refresh_token") or os.getenv("GARMIN_REFRESH_TOKEN")
    if not (client_id and client_secret and refresh):
        raise RuntimeError(
            "Training API oficial não configurada: defina GARMIN_CLIENT_ID, "
            "GARMIN_CLIENT_SECRET e GARMIN_REFRESH_TOKEN (autorize em /oauth/start)."
        )
    basic = _base64.b64encode(f"{client_id}:{client_secret}".encode()).decode()
    response = httpx.post(
        "https://diauth.garmin.com/di-oauth2-service/oauth/token",
        headers={"Authorization": f"Basic {basic}",
                 "Content-Type": "application/x-www-form-urlencoded"},
        data={"grant_type": "refresh_token", "refresh_token": refresh,
              "client_id": client_id},
        timeout=30,
    )
    if response.status_code >= 400:
        raise RuntimeError(
            f"Garmin token refresh -> HTTP {response.status_code}: "
            f"{response.text[:300]}")
    payload = response.json()
    _official_token.update(
        access_token=payload["access_token"],
        refresh_token=payload.get("refresh_token", refresh),
        expires_at=now + int(payload.get("expires_in", 86400)),
    )
    return _official_token["access_token"]


def _official_request(method: str, url: str, payload: dict | None = None) -> dict:
    response = httpx.request(
        method, url,
        headers={"Authorization": f"Bearer {_official_access_token()}",
                 "Content-Type": "application/json"},
        json=payload, timeout=30,
    )
    if response.status_code >= 400:
        raise RuntimeError(f"Training API {method} {url} -> HTTP "
                           f"{response.status_code}: {response.text[:300]}")
    return response.json() if response.content else {"status": response.status_code}


def _official_step(order: int, intensity: str, minutes: float,
                   hr_low: int | None = None, hr_high: int | None = None) -> dict:
    step = {
        "type": "WorkoutStep", "stepOrder": order, "intensity": intensity,
        "description": "", "durationType": "TIME",
        "durationValue": int(minutes * 60), "durationValueType": None,
        "targetType": "OPEN", "targetValue": None,
        "targetValueLow": None, "targetValueHigh": None, "targetValueType": None,
        "secondaryTargetType": None, "secondaryTargetValue": None,
        "secondaryTargetValueLow": None, "secondaryTargetValueHigh": None,
        "secondaryTargetValueType": None, "strokeType": None, "drillType": None,
        "equipmentType": None, "exerciseCategory": None, "exerciseName": None,
        "weightValue": None, "weightDisplayUnit": None,
    }
    if hr_low and hr_high:
        step.update(targetType="HEART_RATE", targetValueLow=float(hr_low),
                    targetValueHigh=float(hr_high))
    return step


def _official_create_running_workout(name, warmup_minutes, repeat, work_minutes,
                                     hr_low, hr_high, recovery_minutes,
                                     cooldown_minutes) -> dict:
    steps, order = [], 1
    if warmup_minutes > 0:
        steps.append(_official_step(order, "WARMUP", warmup_minutes)); order += 1
    work = _official_step(order, "INTERVAL" if repeat > 1 else "ACTIVE",
                          work_minutes, hr_low, hr_high)
    if repeat > 1:
        recovery = _official_step(order + 1, "RECOVERY", recovery_minutes)
        steps.append({"type": "WorkoutRepeatStep", "stepOrder": order,
                      "repeatType": "REPEAT_UNTIL_STEPS_CMPLT",
                      "repeatValue": repeat, "steps": [work, recovery]})
        order += 2
    else:
        steps.append(work); order += 1
    if cooldown_minutes > 0:
        steps.append(_official_step(order, "COOLDOWN", cooldown_minutes))
    total = int((warmup_minutes + repeat * work_minutes
                 + (repeat * recovery_minutes if repeat > 1 else 0)
                 + cooldown_minutes) * 60)
    payload = {
        "workoutName": name, "description": name, "sport": "RUNNING",
        "estimatedDurationInSecs": total, "estimatedDistanceInMeters": None,
        "poolLength": None, "poolLengthUnit": None,
        "workoutProvider": "garmin-mcp", "workoutSourceId": "garmin-mcp",
        "isSessionTransitionEnabled": False,
        "segments": [{"segmentOrder": 1, "sport": "RUNNING",
                      "poolLength": None, "poolLengthUnit": None,
                      "estimatedDurationInSecs": total,
                      "estimatedDistanceInMeters": None, "steps": steps}],
    }
    return _official_request(
        "POST", "https://apis.garmin.com/workoutportal/workout/v2", payload)


async def _oauth_route(scope, receive, send) -> bool:
    """Handle /oauth/start and /oauth/callback. Returns True if handled."""
    path = scope.get("path", "")
    if path not in ("/oauth/start", "/oauth/callback"):
        return False
    client_id = os.getenv("GARMIN_CLIENT_ID", "")
    client_secret = os.getenv("GARMIN_CLIENT_SECRET", "")
    redirect_uri = os.getenv("GARMIN_REDIRECT_URI", "")
    if not redirect_uri:
        host = next((v.decode("latin-1") for k, v in scope.get("headers", [])
                     if k.lower() == b"host"), "")
        redirect_uri = f"https://{host}/oauth/callback"

    async def reply(status: int, body: str, headers=()):
        data = body.encode()
        await send({"type": "http.response.start", "status": status,
                    "headers": [(b"content-type", b"text/html; charset=utf-8"),
                                (b"content-length", str(len(data)).encode()),
                                *headers]})
        await send({"type": "http.response.body", "body": data})

    if not (client_id and client_secret):
        await reply(503, "Defina GARMIN_CLIENT_ID e GARMIN_CLIENT_SECRET primeiro.")
        return True
    if path == "/oauth/start":
        verifier = _secrets.token_urlsafe(64)
        state = _secrets.token_urlsafe(24)
        _oauth_pending[state] = verifier
        challenge = _base64.urlsafe_b64encode(
            _hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
        query = _urlparse.urlencode({
            "client_id": client_id, "code_challenge": challenge,
            "code_challenge_method": "S256", "response_type": "code",
            "redirect_uri": redirect_uri, "state": state})
        await reply(302, "", [(b"location",
                               f"https://connect.garmin.com/oauth2Confirm?{query}".encode())])
        return True
    params = dict(_urlparse.parse_qsl(scope.get("query_string", b"").decode()))
    verifier = _oauth_pending.pop(params.get("state", ""), None)
    if not verifier or "code" not in params:
        await reply(400, "Autorização inválida ou expirada. Recomece em /oauth/start.")
        return True
    basic = _base64.b64encode(f"{client_id}:{client_secret}".encode()).decode()
    response = httpx.post(
        "https://diauth.garmin.com/di-oauth2-service/oauth/token",
        headers={"Authorization": f"Basic {basic}",
                 "Content-Type": "application/x-www-form-urlencoded"},
        data={"grant_type": "authorization_code", "code": params["code"],
              "code_verifier": verifier, "redirect_uri": redirect_uri,
              "client_id": client_id}, timeout=30)
    if response.status_code >= 400:
        await reply(502, f"Garmin recusou a troca do código (HTTP {response.status_code}).")
        return True
    payload = response.json()
    refresh = payload.get("refresh_token", "")
    # Keep tokens in memory so writing works immediately after consent,
    # without a manual copy/paste round-trip. They are lost on restart;
    # the env var remains the durable copy for operators who set it.
    _official_token.update(
        access_token=payload.get("access_token", ""),
        refresh_token=refresh,
        expires_at=time.time() + int(payload.get("expires_in", 86400)),
    )
    await reply(200, "<h1>Autorizado.</h1><p>O servidor já está usando esta "
                     "autorização. Para ela sobreviver a reinícios, copie o valor "
                     "abaixo e cadastre como variável secreta "
                     "<b>GARMIN_REFRESH_TOKEN</b> na sua hospedagem.</p>"
                     f"<pre>{refresh}</pre>")
    return True

class BearerAuthMiddleware:
    """Protect every MCP HTTP request with one server-side bearer token."""

    def __init__(self, app, expected_token: str):
        self.app = app
        self.expected_token = expected_token

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        if await _oauth_route(scope, receive, send):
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
