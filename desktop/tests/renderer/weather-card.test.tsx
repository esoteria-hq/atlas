// Behavior tests for the grounded WeatherCardView inside InfoCards.
import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import type { WeatherCard } from "../../src/contract/generated";
import { InfoCards } from "../../src/renderer/app/cards/InfoCards";

const SAMPLE_WEATHER: WeatherCard = {
  kind: "weather",
  location: "Mountain View",
  region: "California",
  country: "United States",
  timezone: "America/Los_Angeles",
  observed_at: "2026-12-28T13:00",
  condition: "Moderate rain",
  temperature_c: 11.7,
  temperature_f: 53.1,
  feels_like_c: 10.2,
  feels_like_f: 50.4,
  humidity_pct: 88,
  precipitation_mm: 2.4,
  wind_kmh: 18.5,
  is_day: true,
  provider: "open-meteo",
  daily: [
    {
      date: "2026-12-28",
      condition: "Moderate rain",
      high_c: 13.9,
      low_c: 8.1,
      high_f: 57,
      low_f: 46.6,
      precipitation_probability_pct: 95,
      wind_max_kmh: 28,
      sunrise: "2026-12-28T07:22",
      sunset: "2026-12-28T16:58",
    },
    {
      date: "2026-12-29",
      condition: "Partly cloudy",
      high_c: 15.2,
      low_c: 7.4,
      high_f: 59.4,
      low_f: 45.3,
      precipitation_probability_pct: 15,
      wind_max_kmh: 14,
      sunrise: "2026-12-29T07:22",
      sunset: "2026-12-29T16:59",
    },
  ],
  hourly: [
    {
      time: "2026-12-28T13:00",
      condition: "Moderate rain",
      temperature_c: 11.7,
      temperature_f: 53.1,
      precipitation_probability_pct: 95,
      is_day: true,
    },
    {
      time: "2026-12-28T15:00",
      condition: "Light drizzle",
      temperature_c: 12.6,
      temperature_f: 54.7,
      precipitation_probability_pct: 70,
      is_day: true,
    },
  ],
};

describe("WeatherCardView", () => {
  it("renders grounded weather data and switches units, days, and hourly view", () => {
    render(<InfoCards cards={[{ card: SAMPLE_WEATHER, at: null }]} />);

    expect(screen.getByText("Weather · Mountain View, California")).toBeTruthy();
    expect(screen.getByText("12°")).toBeTruthy();
    expect(screen.getByText("Moderate rain")).toBeTruthy();
    expect(screen.getByText("4:58 pm")).toBeTruthy();
    expect(screen.getByText("Open-Meteo")).toBeTruthy();

    fireEvent.click(screen.getByRole("radio", { name: "°F" }));
    expect(screen.getByText("53°")).toBeTruthy();
    expect(screen.getByText("11 mph")).toBeTruthy();

    fireEvent.click(screen.getByRole("button", { name: /Tue Dec 29/ }));
    expect(screen.getByText("Partly cloudy")).toBeTruthy();
    expect(screen.getByText("High 59° / Low 45°")).toBeTruthy();
    expect(screen.getAllByText("15%").length).toBeGreaterThanOrEqual(1);

    fireEvent.click(screen.getByRole("radio", { name: "Hourly" }));
    expect(screen.getByText("1 pm")).toBeTruthy();
    expect(screen.getByText("3 pm")).toBeTruthy();
    expect(screen.getByText("Moderate rain")).toBeTruthy();
    expect(screen.getByText(/Feels like 50°/)).toBeTruthy();
    expect(screen.getAllByText("53°").length).toBeGreaterThanOrEqual(2);
    expect(screen.getByText(/Next 2 hours/)).toBeTruthy();
  });

  it("handles missing hourly and daily entries without crashing", () => {
    render(
      <InfoCards cards={[{ card: { ...SAMPLE_WEATHER, daily: [], hourly: [] }, at: null }]} />,
    );

    expect(screen.getByText("12°")).toBeTruthy();
    expect(screen.queryByRole("radio", { name: "Hourly" })).toBeNull();
  });
});
