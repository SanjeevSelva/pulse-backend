# Understanding the Pulse frontend

This is the website portion of Pulse. It runs by itself, so you can review and change the design while building your Python backend separately. Nothing here calculates football momentum.

## Start here

Open `Documents/ChatGPT/Pulse` in VS Code. In its terminal:

```sh
cd frontend
npm install
npm run dev
```

Open the local link printed in the terminal. Keep that terminal running while using the preview; Ctrl+C stops it. Once dependencies are installed, you only need `npm run dev` on subsequent visits.

## What the files do

| File | Purpose |
| --- | --- |
| `src/main.tsx` | Starts React and loads the styles. |
| `src/App.tsx` | The interface and its interactions: navigation, one active match, alert forms, and the inbox. |
| `src/data.ts` | The one example match and the shapes of teams, matches, and alert preferences. |
| `src/styles.css` | Colors, spacing, cards, dialogs, and layouts for different screen sizes. |
| `src/vite-env.d.ts` | Lets TypeScript understand CSS and other Vite asset imports. |
| `public/favicon.svg` | The small Pulse icon in the browser tab and test notifications. |
| `index.html` | The page React is mounted into. |
| `package.json` | Libraries used by the project and commands to run it. |
| `package-lock.json` | Records exact installed library versions for repeatable installs. |
| `vite.config.ts` | Configures the development server and production build. |
| `tsconfig.json` | Configures TypeScript's checks for coding mistakes. |
| `tests/frontend.spec.ts` | Browser checks for the important user interactions. |
| `playwright.config.ts` | Starts the test server and runs checks at desktop and phone sizes using Chrome. |

## How a click becomes a change

React's `useState` stores values the page can change. For example, `page` switches between Your match and My alerts. React redraws the page when that value changes.

`activeMatch` in `src/data.ts` is the single fixture displayed throughout the website. There is no match list, search, following system, or league selector. When you connect your backend, supply its one active fixture here through the data integration. This preview does not make API calls.

`rules` stores preferences for this active match. An effect copies them into `localStorage`, which is this browser's local storage. Refreshing reloads them. They are not user accounts, are not shared with another device, and are not sent to GitHub or a backend. Single-game rules use their own storage key (`pulse-single-game-rules`); older multi-game prototype preferences are left untouched. Rules referencing a different fixture are not loaded.

`modal` selects which dialog is open. The native HTML dialog keeps keyboard focus inside the popup and supports Escape to close. Alert form validation prevents the same match/event combination being saved twice.

## Notifications: what is real today

You can create, edit, pause, and delete alert preferences. This only saves your choices. It does not watch games or send automatic alerts.

The test button adds a message to the Pulse inbox and attempts a real desktop notification. It asks for browser permission only after you click. If permission is denied or the browser cannot show notifications, the inbox still receives the test. The inbox resets when you reload; alert preferences remain.

Notifications while the site is closed, real event detection, and momentum thresholds are future backend work. The API key must stay in the Python backend, never in frontend code.

## What you can customize first

- Change the theme colors at the top of `src/styles.css`; `--lime` is the accent color.
- Change the headings and descriptive text in `src/App.tsx`.
- Change the single sample fixture in `src/data.ts`.
- Review the phone layout in the smaller-screen media queries at the bottom of the stylesheet.

The comments mark the main sections and explain why the less obvious code exists. The momentum graphic deliberately uses illustrative bars. Replace those bars with your tracker's data later.

## Check your changes

```sh
npm run build
npm test
npm run format:check
```

The build checks types and creates a deployable `dist` folder. Tests open separate temporary Chrome profiles and simulate notification denial rather than requesting OS permission. They cover the single-game layout, fixture-bound alerts, persistence, editing, duplicate validation, the inbox fallback, malformed saved data, and screen width.

These commands do not commit, push, or publish anything. `node_modules`, `dist`, and test outputs are excluded from Git. Keep the source files and lockfile when you eventually choose to commit.
