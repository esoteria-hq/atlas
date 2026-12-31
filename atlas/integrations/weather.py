"""Direct public weather lookup through Open-Meteo's free HTTPS JSON APIs (geocoding + forecast):
returns current conditions, multi-day forecast, precipitation probability, wind, and local
sunrise/sunset times in a single fast request without web search or scraping."""

from __future__ import annotations

import asyncio
import time
from dataclasses import asdict, dataclass
from typing import Any, cast

import httpx

from atlas.info_card_shapes import WeatherCard, WeatherDay, WeatherHour
from atlas.integrations.public_address import PublicOnly
from atlas.integrations.web_pictures import USER_AGENT

PROVIDER = "open-meteo"
_GEOCODE_URL = "https://geocoding-api.open-meteo.com/v1/search"
_FORECAST_URL = "https://api.open-meteo.com/v1/forecast"
_SECONDS = 8.0
_CACHE_TTL_SECONDS = 600.0
_MAX_CACHE_ENTRIES = 64
_DEFAULT_DAYS = 7
_MAX_DAYS = 16

_CURRENT_FIELDS = (
    "temperature_2m,apparent_temperature,relative_humidity_2m,precipitation,"
    "weather_code,wind_speed_10m,is_day"
)
_DAILY_FIELDS = (
    "weather_code,temperature_2m_max,temperature_2m_min,precipitation_sum,"
    "precipitation_probability_max,sunrise,sunset,uv_index_max,wind_speed_10m_max"
)
_HOURLY_FIELDS = "temperature_2m,precipitation_probability,weather_code,is_day"
_FORECAST_HOURS = 24

_WMO_CONDITIONS: dict[int, str] = {
    0: "Clear sky",
    1: "Mainly clear",
    2: "Partly cloudy",
    3: "Overcast",
    45: "Fog",
    48: "Depositing rime fog",
    51: "Light drizzle",
    53: "Moderate drizzle",
    55: "Dense drizzle",
    56: "Light freezing drizzle",
    57: "Dense freezing drizzle",
    61: "Slight rain",
    63: "Moderate rain",
    65: "Heavy rain",
    66: "Light freezing rain",
    67: "Heavy freezing rain",
    71: "Slight snow",
    73: "Moderate snow",
    75: "Heavy snow",
    77: "Snow grains",
    80: "Slight rain showers",
    81: "Moderate rain showers",
    82: "Violent rain showers",
    85: "Slight snow showers",
    86: "Heavy snow showers",
    95: "Thunderstorm",
    96: "Thunderstorm with slight hail",
    99: "Thunderstorm with heavy hail",
}


class WeatherError(Exception):
    """A weather lookup failed, in plain words for the model."""


@dataclass(frozen=True)
class WeatherQuery:
    location: str | None = None
    latitude: float | None = None
    longitude: float | None = None
    days: int = _DEFAULT_DAYS
    fresh: bool = False


@dataclass(frozen=True)
class WeatherLocation:
    name: str
    latitude: float
    longitude: float
    timezone: str
    region: str | None = None
    country: str | None = None


@dataclass(frozen=True)
class CurrentWeather:
    observed_at: str
    condition: str
    temperature_c: float
    temperature_f: float
    feels_like_c: float
    feels_like_f: float
    humidity_pct: int
    precipitation_mm: float
    wind_kmh: float
    is_day: bool


@dataclass(frozen=True)
class DailyForecast:
    date: str
    condition: str
    high_c: float
    low_c: float
    high_f: float
    low_f: float
    precipitation_mm: float
    precipitation_probability_pct: int
    wind_max_kmh: float
    uv_index_max: float | None
    sunrise: str | None
    sunset: str | None


@dataclass(frozen=True)
class HourlyForecast:
    time: str
    condition: str
    temperature_c: float
    temperature_f: float
    precipitation_probability_pct: int
    is_day: bool


@dataclass(frozen=True)
class WeatherForecast:
    location: WeatherLocation
    current: CurrentWeather
    daily: tuple[DailyForecast, ...]
    hourly: tuple[HourlyForecast, ...] = ()
    cached: bool = False

    def to_payload(self) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "provider": PROVIDER,
            "cached": self.cached,
            "location": asdict(self.location),
            "current": asdict(self.current),
            "daily": [asdict(day) for day in self.daily],
        }
        if self.hourly:
            payload["hourly"] = [asdict(hour) for hour in self.hourly]
        return payload

    def to_card(self) -> WeatherCard:
        return WeatherCard(
            location=self.location.name,
            region=self.location.region,
            country=self.location.country,
            timezone=self.location.timezone,
            observed_at=self.current.observed_at,
            condition=self.current.condition,
            temperature_c=self.current.temperature_c,
            temperature_f=self.current.temperature_f,
            feels_like_c=self.current.feels_like_c,
            feels_like_f=self.current.feels_like_f,
            humidity_pct=self.current.humidity_pct,
            precipitation_mm=self.current.precipitation_mm,
            wind_kmh=self.current.wind_kmh,
            is_day=self.current.is_day,
            provider=PROVIDER,
            daily=[
                WeatherDay(
                    date=day.date,
                    condition=day.condition,
                    high_c=day.high_c,
                    low_c=day.low_c,
                    high_f=day.high_f,
                    low_f=day.low_f,
                    precipitation_probability_pct=day.precipitation_probability_pct,
                    wind_max_kmh=day.wind_max_kmh,
                    sunrise=day.sunrise,
                    sunset=day.sunset,
                )
                for day in self.daily
            ],
            hourly=[
                WeatherHour(
                    time=hour.time,
                    condition=hour.condition,
                    temperature_c=hour.temperature_c,
                    temperature_f=hour.temperature_f,
                    precipitation_probability_pct=hour.precipitation_probability_pct,
                    is_day=hour.is_day,
                )
                for hour in self.hourly
            ],
        )


type _CacheKey = tuple[str, int]
_cache: dict[_CacheKey, tuple[float, WeatherForecast]] = {}


def clear_cache() -> None:
    """Clear the in-memory weather cache (for tests)."""
    _cache.clear()


def transport() -> httpx.AsyncBaseTransport:
    """How Open-Meteo requests go out: public https hosts only. Tests stand in their own."""
    return PublicOnly()


def _condition_name(code: object) -> str:
    if isinstance(code, bool) or not isinstance(code, int | float):
        return "Unknown"
    return _WMO_CONDITIONS.get(int(code), f"Weather code {int(code)}")


def _c_to_f(celsius: float) -> float:
    return round(celsius * 9.0 / 5.0 + 32.0, 1)


def _float(value: object, default: float = 0.0) -> float:
    if isinstance(value, bool) or not isinstance(value, int | float):
        return default
    return round(float(value), 1)


def _opt_float(value: object) -> float | None:
    if isinstance(value, bool) or not isinstance(value, int | float):
        return None
    return round(float(value), 1)


def _int(value: object, default: int = 0) -> int:
    if isinstance(value, bool) or not isinstance(value, int | float):
        return default
    return round(float(value))


def _str(value: object) -> str | None:
    if isinstance(value, str) and value.strip():
        return value.strip()
    return None


def _item(seq: object, index: int) -> object:
    if isinstance(seq, list):
        items = cast(list[object], seq)
        if index < len(items):
            return items[index]
    return None


def _extract_results(data: object) -> list[dict[str, Any]]:
    if not isinstance(data, dict):
        return []
    raw_results = cast(dict[str, Any], data).get("results")
    if not isinstance(raw_results, list):
        return []
    return [
        cast(dict[str, Any], entry)
        for entry in cast(list[object], raw_results)
        if isinstance(entry, dict)
    ]


def _match_hint(entries: list[dict[str, Any]], qualifiers: list[str]) -> dict[str, Any]:
    if not qualifiers:
        return entries[0]
    for entry in entries:
        haystack = " ".join(
            str(entry.get(field) or "") for field in ("admin1", "admin2", "country", "country_code")
        ).lower()
        if all(part in haystack for part in qualifiers):
            return entry
    return entries[0]


async def _geocode(http: httpx.AsyncClient, query: str) -> WeatherLocation:
    cleaned = query.strip()
    response = await http.get(
        _GEOCODE_URL,
        params={"name": cleaned, "count": 5, "language": "en", "format": "json"},
    )
    if response.status_code != 200:
        raise WeatherError(f"Weather geocoding failed with HTTP {response.status_code}.")
    data: object = response.json()
    results = _extract_results(data)
    qualifiers: list[str] = []
    if not results and "," in cleaned:
        parts = [part.strip() for part in cleaned.split(",") if part.strip()]
        if parts:
            qualifiers = [part.lower() for part in parts[1:]]
            retry = await http.get(
                _GEOCODE_URL,
                params={"name": parts[0], "count": 10, "language": "en", "format": "json"},
            )
            if retry.status_code == 200:
                retry_data: object = retry.json()
                results = _extract_results(retry_data)
    if not results:
        raise WeatherError(f"Could not find a location matching {query!r}.")
    picked = _match_hint(results, qualifiers)
    lat = picked.get("latitude")
    lon = picked.get("longitude")
    if not isinstance(lat, int | float) or not isinstance(lon, int | float):
        raise WeatherError(f"Geocoding returned no coordinates for {query!r}.")
    return WeatherLocation(
        name=_str(picked.get("name")) or cleaned,
        latitude=float(lat),
        longitude=float(lon),
        timezone=_str(picked.get("timezone")) or "UTC",
        region=_str(picked.get("admin1")),
        country=_str(picked.get("country")),
    )


def _parse_forecast(location: WeatherLocation, data: dict[str, Any]) -> WeatherForecast:
    timezone = _str(data.get("timezone")) or location.timezone
    resolved = WeatherLocation(
        name=location.name,
        latitude=location.latitude,
        longitude=location.longitude,
        timezone=timezone,
        region=location.region,
        country=location.country,
    )
    cur_raw = data.get("current")
    cur = cast(dict[str, Any], cur_raw) if isinstance(cur_raw, dict) else {}
    temp_c = _float(cur.get("temperature_2m"))
    feels_c = _float(cur.get("apparent_temperature"))
    is_day_raw = cur.get("is_day")
    current = CurrentWeather(
        observed_at=_str(cur.get("time")) or "",
        condition=_condition_name(cur.get("weather_code")),
        temperature_c=temp_c,
        temperature_f=_c_to_f(temp_c),
        feels_like_c=feels_c,
        feels_like_f=_c_to_f(feels_c),
        humidity_pct=_int(cur.get("relative_humidity_2m")),
        precipitation_mm=_float(cur.get("precipitation")),
        wind_kmh=_float(cur.get("wind_speed_10m")),
        is_day=bool(is_day_raw) if isinstance(is_day_raw, int | bool) else True,
    )
    daily_raw = data.get("daily")
    daily_map = cast(dict[str, Any], daily_raw) if isinstance(daily_raw, dict) else {}
    dates_raw = daily_map.get("time")
    dates = [str(d) for d in cast(list[object], dates_raw)] if isinstance(dates_raw, list) else []
    days: list[DailyForecast] = []
    for idx, date in enumerate(dates):
        high_c = _float(_item(daily_map.get("temperature_2m_max"), idx))
        low_c = _float(_item(daily_map.get("temperature_2m_min"), idx))
        days.append(
            DailyForecast(
                date=date,
                condition=_condition_name(_item(daily_map.get("weather_code"), idx)),
                high_c=high_c,
                low_c=low_c,
                high_f=_c_to_f(high_c),
                low_f=_c_to_f(low_c),
                precipitation_mm=_float(_item(daily_map.get("precipitation_sum"), idx)),
                precipitation_probability_pct=_int(
                    _item(daily_map.get("precipitation_probability_max"), idx)
                ),
                wind_max_kmh=_float(_item(daily_map.get("wind_speed_10m_max"), idx)),
                uv_index_max=_opt_float(_item(daily_map.get("uv_index_max"), idx)),
                sunrise=_str(_item(daily_map.get("sunrise"), idx)),
                sunset=_str(_item(daily_map.get("sunset"), idx)),
            )
        )
    hourly_raw = data.get("hourly")
    hourly_map = cast(dict[str, Any], hourly_raw) if isinstance(hourly_raw, dict) else {}
    times_raw = hourly_map.get("time")
    times = [str(t) for t in cast(list[object], times_raw)] if isinstance(times_raw, list) else []
    hours: list[HourlyForecast] = []
    for idx, hour_time in enumerate(times[:_FORECAST_HOURS]):
        hour_temp_c = _float(_item(hourly_map.get("temperature_2m"), idx))
        hour_is_day = _item(hourly_map.get("is_day"), idx)
        hours.append(
            HourlyForecast(
                time=hour_time,
                condition=_condition_name(_item(hourly_map.get("weather_code"), idx)),
                temperature_c=hour_temp_c,
                temperature_f=_c_to_f(hour_temp_c),
                precipitation_probability_pct=_int(
                    _item(hourly_map.get("precipitation_probability"), idx)
                ),
                is_day=bool(hour_is_day) if isinstance(hour_is_day, int | bool) else True,
            )
        )
    return WeatherForecast(
        location=resolved,
        current=current,
        daily=tuple(days),
        hourly=tuple(hours),
        cached=False,
    )


def _cache_key(
    location: str | None, latitude: float | None, longitude: float | None, days: int
) -> _CacheKey:
    if location is not None:
        return (f"loc:{location.strip().lower()}", days)
    assert latitude is not None and longitude is not None
    return (f"geo:{latitude:.4f},{longitude:.4f}", days)


def _cached(key: _CacheKey, now: float) -> WeatherForecast | None:
    hit = _cache.get(key)
    if hit is None:
        return None
    stored_at, forecast = hit
    if now - stored_at > _CACHE_TTL_SECONDS:
        _cache.pop(key, None)
        return None
    return WeatherForecast(
        location=forecast.location,
        current=forecast.current,
        daily=forecast.daily,
        hourly=forecast.hourly,
        cached=True,
    )


def _remember(key: _CacheKey, forecast: WeatherForecast, now: float) -> None:
    _cache[key] = (now, forecast)
    while len(_cache) > _MAX_CACHE_ENTRIES:
        oldest = min(_cache, key=lambda k: _cache[k][0])
        _cache.pop(oldest, None)


async def fetch_forecast(query: WeatherQuery, *, now: float | None = None) -> WeatherForecast:
    """Fetch live current weather and up to 16 days of daily forecast + sunrise/sunset from
    Open-Meteo by place name/postal code or coordinates."""
    clamped_days = max(1, min(query.days, _MAX_DAYS))
    timestamp = (
        time.monotonic()  # real clock: a cache's freshness
        if now is None
        else now
    )
    key = _cache_key(query.location, query.latitude, query.longitude, clamped_days)
    if not query.fresh and (hit := _cached(key, timestamp)) is not None:
        return hit
    try:
        async with (
            asyncio.timeout(_SECONDS),
            httpx.AsyncClient(
                timeout=_SECONDS,
                follow_redirects=False,
                trust_env=False,
                transport=transport(),
                headers={"User-Agent": USER_AGENT},
            ) as http,
        ):
            if query.latitude is not None and query.longitude is not None:
                label = (
                    query.location.strip()
                    if query.location and query.location.strip()
                    else f"{query.latitude:.4f}, {query.longitude:.4f}"
                )
                resolved = WeatherLocation(
                    name=label,
                    latitude=query.latitude,
                    longitude=query.longitude,
                    timezone="auto",
                )
            else:
                assert query.location is not None
                resolved = await _geocode(http, query.location)
            response = await http.get(
                _FORECAST_URL,
                params={
                    "latitude": resolved.latitude,
                    "longitude": resolved.longitude,
                    "timezone": "auto",
                    "forecast_days": clamped_days,
                    "forecast_hours": _FORECAST_HOURS,
                    "current": _CURRENT_FIELDS,
                    "daily": _DAILY_FIELDS,
                    "hourly": _HOURLY_FIELDS,
                },
            )
            if response.status_code != 200:
                raise WeatherError(f"Weather forecast failed with HTTP {response.status_code}.")
            raw = response.json()
            if not isinstance(raw, dict):
                raise WeatherError("Weather forecast returned an unexpected response.")
            forecast = _parse_forecast(resolved, cast(dict[str, Any], raw))
    except WeatherError:
        raise
    except (httpx.TimeoutException, TimeoutError) as error:
        raise WeatherError("The weather service timed out.") from error
    except (httpx.HTTPError, ValueError) as error:
        raise WeatherError(f"Weather lookup failed: {error}") from error
    _remember(key, forecast, timestamp)
    return forecast
