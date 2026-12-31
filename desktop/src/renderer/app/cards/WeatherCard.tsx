// Grounded weather and multi-day/hourly forecast card rendered from GetWeather data.
import { useState } from "react";
import type { WeatherCard, WeatherDay, WeatherHour } from "../../../contract/generated";
import { CardFrame } from "../../components/card-frame";
import { Segmented } from "../../components/ui/segmented";
import { cn } from "../../lib/utils";

type TempUnit = "C" | "F";
type ViewMode = "daily" | "hourly";

const WEEKDAYS = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"] as const;
const MONTHS = [
  "Jan",
  "Feb",
  "Mar",
  "Apr",
  "May",
  "Jun",
  "Jul",
  "Aug",
  "Sep",
  "Oct",
  "Nov",
  "Dec",
] as const;

function parseIsoParts(value: string): { year: number; month: number; day: number } | null {
  const match = /^(\d{4})-(\d{2})-(\d{2})/.exec(value.trim());
  if (!match) return null;
  const year = Number(match[1]);
  const month = Number(match[2]);
  const day = Number(match[3]);
  if (!Number.isFinite(year) || month < 1 || month > 12 || day < 1 || day > 31) return null;
  return { year, month, day };
}

function dayShortLabel(isoDate: string): string {
  const parts = parseIsoParts(isoDate);
  if (!parts) return isoDate;
  const utc = new Date(Date.UTC(parts.year, parts.month - 1, parts.day));
  return WEEKDAYS[utc.getUTCDay()] ?? isoDate;
}

function dayFullLabel(isoDate: string): string {
  const parts = parseIsoParts(isoDate);
  if (!parts) return isoDate;
  const utc = new Date(Date.UTC(parts.year, parts.month - 1, parts.day));
  const weekday = WEEKDAYS[utc.getUTCDay()] ?? "";
  const month = MONTHS[parts.month - 1] ?? "";
  return `${weekday} ${month} ${parts.day}`;
}

function formatClockTime(iso: string | null | undefined): string | null {
  if (!iso) return null;
  const match = /T(\d{2}):(\d{2})/.exec(iso);
  if (!match) return null;
  const hour24 = Number(match[1]);
  const minute = Number(match[2]);
  if (!Number.isFinite(hour24) || !Number.isFinite(minute)) return null;
  if (hour24 === 0 && minute === 0) return "midnight";
  if (hour24 === 12 && minute === 0) return "noon";
  const period = hour24 >= 12 ? "pm" : "am";
  const hour12 = hour24 % 12 === 0 ? 12 : hour24 % 12;
  return minute === 0
    ? `${hour12} ${period}`
    : `${hour12}:${String(minute).padStart(2, "0")} ${period}`;
}

function formatTemp(celsius: number, fahrenheit: number, unit: TempUnit): string {
  const value = unit === "C" ? celsius : fahrenheit;
  return `${Math.round(value)}°`;
}

function formatWind(kmh: number, unit: TempUnit): string {
  if (unit === "F") {
    return `${Math.round(kmh * 0.621371)} mph`;
  }
  return `${Math.round(kmh)} km/h`;
}

type WeatherGlyph = "sun" | "cloud" | "rain" | "snow" | "storm" | "fog";

function glyphForCondition(condition: string): WeatherGlyph {
  const lower = condition.toLowerCase();
  if (lower.includes("thunder")) return "storm";
  if (lower.includes("snow")) return "snow";
  if (lower.includes("rain") || lower.includes("drizzle") || lower.includes("shower"))
    return "rain";
  if (lower.includes("fog")) return "fog";
  if (lower.includes("clear") || lower.includes("sun")) return "sun";
  return "cloud";
}

function WeatherGlyphIcon({ condition, className }: { condition: string; className?: string }) {
  const glyph = glyphForCondition(condition);
  return (
    <svg
      width="16"
      height="16"
      viewBox="0 0 16 16"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.4"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
      className={cn("shrink-0", className)}
    >
      {glyph === "sun" && (
        <>
          <circle cx="8" cy="8" r="2.8" />
          <path d="M8 2.2v1.3M8 12.5v1.3M2.2 8h1.3M12.5 8h1.3M3.9 3.9l.9.9M11.2 11.2l.9.9M12.1 3.9l-.9.9M4.8 11.2l-.9.9" />
        </>
      )}
      {glyph === "cloud" && (
        <path d="M4.5 11.5h7.2a2.3 2.3 0 0 0 .3-4.58A3.8 3.8 0 0 0 4.6 6.2 2.7 2.7 0 0 0 4.5 11.5Z" />
      )}
      {glyph === "fog" && (
        <>
          <path d="M3 6.5h10M2.5 9.5h11M4 12.5h8" />
        </>
      )}
      {glyph === "rain" && (
        <>
          <path d="M4.5 9.8h7.2a2.3 2.3 0 0 0 .3-4.58A3.8 3.8 0 0 0 4.6 4.5 2.7 2.7 0 0 0 4.5 9.8Z" />
          <path d="M5.6 12.1l-.6 1.4M8.4 12.1l-.6 1.4M11.2 12.1l-.6 1.4" />
        </>
      )}
      {glyph === "snow" && (
        <>
          <path d="M4.5 9.8h7.2a2.3 2.3 0 0 0 .3-4.58A3.8 3.8 0 0 0 4.6 4.5 2.7 2.7 0 0 0 4.5 9.8Z" />
          <circle cx="5.6" cy="12.6" r="0.6" fill="currentColor" stroke="none" />
          <circle cx="8.2" cy="13.2" r="0.6" fill="currentColor" stroke="none" />
          <circle cx="10.8" cy="12.6" r="0.6" fill="currentColor" stroke="none" />
        </>
      )}
      {glyph === "storm" && (
        <>
          <path d="M4.5 9.6h7.2a2.3 2.3 0 0 0 .3-4.58A3.8 3.8 0 0 0 4.6 4.3 2.7 2.7 0 0 0 4.5 9.6Z" />
          <path d="M8.4 10.4 6.9 12.6h1.7l-.9 1.9" />
        </>
      )}
    </svg>
  );
}

function DailyCurve({
  days,
  selectedIndex,
  unit,
}: {
  days: readonly WeatherDay[];
  selectedIndex: number;
  unit: TempUnit;
}) {
  if (days.length === 0) return null;
  const temps = days.map((day) => (unit === "C" ? day.high_c : day.high_f));
  const min = Math.min(...temps) - 1.5;
  const max = Math.max(...temps) + 1.5;
  const span = Math.max(max - min, 1);
  const width = 560;
  const padX = 36;
  const points = days.map((day, idx) => ({
    day,
    x: days.length === 1 ? width / 2 : padX + (idx * (width - padX * 2)) / (days.length - 1),
    y: 58 - (((unit === "C" ? day.high_c : day.high_f) - min) / span) * 38,
  }));
  const firstPoint = points[0];
  const lastPoint = points.at(-1);
  if (!firstPoint || !lastPoint) return null;

  let linePath = `M ${firstPoint.x} ${firstPoint.y}`;
  for (let i = 0; i < points.length - 1; i++) {
    const curr = points[i];
    const next = points[i + 1];
    if (!curr || !next) continue;
    const mx = (curr.x + next.x) / 2;
    linePath += ` C ${mx} ${curr.y}, ${mx} ${next.y}, ${next.x} ${next.y}`;
  }
  const areaPath =
    points.length > 1 ? `${linePath} L ${lastPoint.x} 70 L ${firstPoint.x} 70 Z` : null;

  return (
    <svg
      viewBox={`0 0 ${width} 76`}
      className="block h-[76px] w-full overflow-visible"
      aria-hidden="true"
    >
      <line x1="12" y1="70" x2={width - 12} y2="70" className="stroke-hair-2" strokeWidth="1" />
      {areaPath && <path d={areaPath} className="fill-ink/[0.06]" />}
      {points.length > 1 && (
        <path
          d={linePath}
          fill="none"
          className="stroke-ink"
          strokeWidth="1.5"
          strokeLinecap="round"
        />
      )}
      {points.map(({ day, x, y }, i) => {
        const active = i === selectedIndex;
        return (
          <g key={day.date}>
            <circle
              cx={x}
              cy={y}
              r={active ? 3.8 : 2.4}
              className={active ? "fill-ink stroke-ink" : "fill-paper-2 stroke-ink"}
              strokeWidth="1.4"
            />
            <text
              x={x}
              y={y - 9}
              textAnchor="middle"
              className={cn(
                "text-[11px] tabular-nums",
                active ? "fill-ink font-bold" : "fill-ink-3 font-medium",
              )}
            >
              {formatTemp(day.high_c, day.high_f, unit)}
            </text>
          </g>
        );
      })}
    </svg>
  );
}

function HourlyStrip({ hours, unit }: { hours: readonly WeatherHour[]; unit: TempUnit }) {
  const shown = hours.slice(0, 8);
  return (
    <div className="grid grid-cols-4 gap-1.5 sm:grid-cols-8">
      {shown.map((hour) => (
        <div
          key={hour.time}
          className="flex flex-col items-center gap-1 rounded-inset bg-paper px-1.5 py-2 text-center shadow-(--shadow-line)"
        >
          <span className="text-[11px] text-ink-3 tabular-nums">
            {formatClockTime(hour.time) ?? hour.time}
          </span>
          <WeatherGlyphIcon condition={hour.condition} className="text-ink-2" />
          <span className="text-meta font-medium text-ink tabular-nums">
            {formatTemp(hour.temperature_c, hour.temperature_f, unit)}
          </span>
          <span className="text-[11px] text-ink-3 tabular-nums">
            {hour.precipitation_probability_pct}%
          </span>
        </div>
      ))}
    </div>
  );
}

export function WeatherCardView({ card }: { card: WeatherCard }) {
  const [unit, setUnit] = useState<TempUnit>("C");
  const [mode, setMode] = useState<ViewMode>("daily");
  const [selectedDay, setSelectedDay] = useState(0);

  const dailyList = card.daily ?? [];
  const hourlyList = card.hourly ?? [];
  const visibleDays = dailyList.slice(0, 7);
  const safeDayIndex = visibleDays.length > 0 ? Math.min(selectedDay, visibleDays.length - 1) : 0;
  const effectiveDayIndex = mode === "hourly" ? 0 : safeDayIndex;
  const activeDay = visibleDays[effectiveDayIndex] ?? null;
  const hasHourly = hourlyList.length > 0;
  const showingToday = effectiveDayIndex === 0;

  const handleModeChange = (next: ViewMode) => {
    setMode(next);
    if (next === "hourly") setSelectedDay(0);
  };

  const headingPlace = card.region ? `${card.location}, ${card.region}` : card.location;
  const primaryTemp =
    showingToday || !activeDay
      ? formatTemp(card.temperature_c, card.temperature_f, unit)
      : formatTemp(activeDay.high_c, activeDay.high_f, unit);
  const primaryCondition = showingToday || !activeDay ? card.condition : activeDay.condition;
  const subLine =
    showingToday && activeDay
      ? `Feels like ${formatTemp(card.feels_like_c, card.feels_like_f, unit)} · High ${formatTemp(activeDay.high_c, activeDay.high_f, unit)} / Low ${formatTemp(activeDay.low_c, activeDay.low_f, unit)}`
      : activeDay
        ? `High ${formatTemp(activeDay.high_c, activeDay.high_f, unit)} / Low ${formatTemp(activeDay.low_c, activeDay.low_f, unit)}`
        : `Feels like ${formatTemp(card.feels_like_c, card.feels_like_f, unit)}`;

  const rainPct = activeDay?.precipitation_probability_pct ?? null;
  const windValue =
    showingToday || !activeDay
      ? formatWind(card.wind_kmh ?? 0, unit)
      : formatWind(activeDay.wind_max_kmh ?? 0, unit);
  const sunrise = formatClockTime(activeDay?.sunrise);
  const sunset = formatClockTime(activeDay?.sunset);

  return (
    <CardFrame label={`Weather for ${headingPlace}`}>
      <div className="flex flex-col gap-3.5" data-card-kind="weather">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex min-w-0 items-center gap-1.5 text-faint font-medium text-ink-3">
            <WeatherGlyphIcon condition={primaryCondition} />
            <span className="truncate">Weather · {headingPlace}</span>
          </div>
          <div className="flex flex-wrap items-center gap-1.5">
            {hasHourly && visibleDays.length > 0 && (
              <Segmented<ViewMode>
                label="Forecast view"
                size="sm"
                value={mode}
                onChange={handleModeChange}
                options={[
                  { value: "daily", label: `${visibleDays.length} days` },
                  { value: "hourly", label: "Hourly" },
                ]}
              />
            )}
            <Segmented<TempUnit>
              label="Temperature unit"
              size="sm"
              value={unit}
              onChange={setUnit}
              options={[
                { value: "C", label: "°C" },
                { value: "F", label: "°F" },
              ]}
            />
          </div>
        </div>

        <div className="flex flex-wrap items-end justify-between gap-3">
          <div className="flex items-baseline gap-3">
            <span className="text-[36px] leading-none font-bold tracking-tight text-ink tabular-nums">
              {primaryTemp}
            </span>
            <div className="min-w-0">
              <div className="text-body font-medium text-ink">{primaryCondition}</div>
              <div className="text-meta text-ink-3 tabular-nums">{subLine}</div>
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-4 text-faint text-ink-3">
            {rainPct !== null && (
              <div>
                <div>Rain</div>
                <div className="text-meta font-medium text-ink tabular-nums">{rainPct}%</div>
              </div>
            )}
            <div>
              <div>Wind</div>
              <div className="text-meta font-medium text-ink tabular-nums">{windValue}</div>
            </div>
            {showingToday && (
              <div>
                <div>Humidity</div>
                <div className="text-meta font-medium text-ink tabular-nums">
                  {card.humidity_pct ?? 0}%
                </div>
              </div>
            )}
            {sunset && (
              <div>
                <div>Sunset</div>
                <div className="text-meta font-medium text-ink tabular-nums">{sunset}</div>
              </div>
            )}
          </div>
        </div>

        {mode === "hourly" && hasHourly ? (
          <HourlyStrip hours={hourlyList} unit={unit} />
        ) : (
          visibleDays.length > 0 && (
            <div className="flex flex-col gap-1.5">
              <DailyCurve days={visibleDays} selectedIndex={safeDayIndex} unit={unit} />
              <div
                className="grid gap-1"
                style={{
                  gridTemplateColumns: `repeat(${visibleDays.length}, minmax(0, 1fr))`,
                }}
              >
                {visibleDays.map((day, index) => {
                  const active = index === safeDayIndex;
                  return (
                    <button
                      key={day.date}
                      type="button"
                      data-raw="chip"
                      aria-pressed={active}
                      aria-label={`${dayFullLabel(day.date)}, ${day.condition}, high ${formatTemp(day.high_c, day.high_f, unit)}, low ${formatTemp(day.low_c, day.low_f, unit)}`}
                      onClick={() => setSelectedDay(index)}
                      className={cn(
                        "flex flex-col items-center gap-1 rounded-inset px-1 py-1.5 text-center transition-colors duration-150",
                        active ? "bg-paper-3 shadow-(--shadow-edge)" : "hover:bg-paper",
                      )}
                    >
                      <span className="text-faint font-medium text-ink-2">
                        {dayShortLabel(day.date)}
                      </span>
                      <WeatherGlyphIcon condition={day.condition} className="text-ink-2" />
                      <span className="text-faint font-medium text-ink tabular-nums">
                        {formatTemp(day.high_c, day.high_f, unit)}{" "}
                        <span className="font-normal text-ink-3">
                          {formatTemp(day.low_c, day.low_f, unit)}
                        </span>
                      </span>
                      <span className="text-[11px] text-ink-3 tabular-nums">
                        {day.precipitation_probability_pct}%
                      </span>
                    </button>
                  );
                })}
              </div>
            </div>
          )
        )}

        <div className="flex flex-wrap items-center justify-between gap-2 border-t border-hair-2 pt-2 text-faint text-ink-3">
          <span>
            {mode === "hourly" && hasHourly
              ? `Next ${Math.min(hourlyList.length, 8)} hours${sunrise && sunset ? ` · Sunrise ${sunrise} · Sunset ${sunset}` : ""}`
              : activeDay
                ? `${dayFullLabel(activeDay.date)}${sunrise && sunset ? ` · Sunrise ${sunrise} · Sunset ${sunset}` : ""}`
                : card.timezone}
          </span>
          <span>{card.provider === "open-meteo" ? "Open-Meteo" : card.provider}</span>
        </div>
      </div>
    </CardFrame>
  );
}
