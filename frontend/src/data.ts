// Presentation fixtures only. Replace this module with the backend integration later.
// Types describe the fields the UI expects when you connect real match data.
export type Team = { name: string; short: string; color: string; code: string };
export type Match = {
  id: string;
  league: string;
  home: Team;
  away: Team;
  score: [number, number];
  minute: number;
  time?: string;
  venue: string;
  possession: [number, number];
  shots: [number, number];
  corners: [number, number];
};
// A single fixture is the entire dashboard input. Replace it with your API response later.
export const activeMatch: Match = {
  id: "ars-che",
  league: "Premier League",
  home: { name: "Arsenal", short: "ARS", color: "#d75b51", code: "A" },
  away: { name: "Chelsea", short: "CHE", color: "#6494df", code: "C" },
  score: [2, 1],
  minute: 67,
  venue: "Emirates Stadium, London",
  possession: [61, 39],
  shots: [7, 3],
  corners: [6, 2],
};
// Rules store user choices; nothing in this file monitors or delivers match events.
export type AlertRule = {
  id: string;
  matchId: string;
  event: string;
  enabled: boolean;
};
export type Notice = { id: string; title: string; body: string; time: string };
export const eventOptions = [
  "Goal scored",
  "Match starts",
  "Half-time",
  "Full-time",
];
