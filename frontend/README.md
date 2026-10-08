# Pulse frontend

A responsive React + TypeScript preview for the Pulse football dashboard. All fixtures, match statistics, and momentum graphics are illustrative; no backend requests are made.

Start with [WALKTHROUGH.md](./WALKTHROUGH.md) for a plain-language explanation of the files, interactions, and future backend connection.

## Run locally

Use Node.js 22.12+ or 24+.

```sh
cd frontend
npm ci
npm run dev
```

Open the local address printed by Vite. For a production build, run `npm run build`; to serve that build locally, run `npm run preview`.

## Included interactions

- Inspect one active match with its sample score, statistics, and illustrative momentum graphic.
- Alert preferences automatically target that match; there is no multi-game browser.
- Create, edit, pause, enable, and delete alert preferences; rules are saved in this browser.
- Send a test notification. The inbox always receives the test; a desktop notification is also attempted if supported and permitted. Desktop notification support varies by browser and requires a secure context (HTTPS or localhost). There is no background delivery or automatic match monitoring.

## Backend handoff

`src/data.ts` contains a typed demo fixture and alert rule shapes. `src/App.tsx` contains presentation state and browser-local alert preferences. Replace the active fixture with your API data and connect alert preferences to your backend when ready. The momentum chart is explicitly illustrative and contains no momentum algorithm. No API keys belong in the frontend.

Google Fonts supplies DM Sans and Manrope; system sans-serif is the fallback when offline.
