# raiderz-forever

A free web tool for WoW: Forever players. Look up a character or a guild, see how the character ranks, and compare two characters side by side.

Data comes from the Battle.net API. Characters are cached in a Turso (libSQL) database, so repeat lookups don't hit Blizzard.

## Features

- Character armory: equipment with tooltips, stats, weapon DPS and weapon type
- Raiderz Score with a full breakdown of where the points come from
- Rankings: global, per class, per role and per spec, for the normal or the selected ruleset
- Score history per character
- Compare two characters
- Shareable links (`#/eu/First/Last`)
- English and Turkish, light and dark theme

## How the score works

The score only uses stats. Item level and gear quality are not counted.

```
score = 1000 × Stats × CapEfficiency × (Level / 60)^1.2
```

- **Stats**: each stat for the spec is compared with a target. Stats earlier in the spec's priority list weigh more. Going past a target helps a little, but it saturates.
- **CapEfficiency**: missing hit, expertise or defense is a direct loss. Going over a cap earns nothing.
- **Level**: lower levels score lower.
- A level 60 character at every target with every cap met scores 1000.

The spec is detected from the character. Targets, priorities and caps live in
[`raiderz-forever-api/app/config/forever_table.json`](raiderz-forever-api/app/config/forever_table.json).
The targets are estimates; once enough level 60 characters are stored you can fit them to real data:

```
cd raiderz-forever-api
python -m app.calibrate           # dry run, prints the result
python -m app.calibrate --apply   # store it
```

## Project layout

```
raiderz-forever-api/   FastAPI backend (Python 3.12)
raiderz-forever-ui/    React + Vite + TypeScript frontend
```

## Running locally

You need Python 3.12, Node 22, a [Battle.net API client](https://develop.battle.net/) and a [Turso](https://turso.tech/) database.

**API**

```
cd raiderz-forever-api
python -m venv .venv
.venv\Scripts\activate            # Linux/macOS: source .venv/bin/activate
pip install -r requirements.txt
copy .env.example .env            # then fill it in
uvicorn app.main:app --reload --port 4000
```

**UI**

```
cd raiderz-forever-ui
npm install
npm run dev
```

The UI talks to `http://127.0.0.1:4000` by default. Set `VITE_API_BASE_URL` to change it.

## Configuration

Set these in `raiderz-forever-api/.env` (see `.env.example`).

| Variable | Required | Purpose |
|---|---|---|
| `TURSO_DATABASE_URL`, `TURSO_AUTH_TOKEN` | yes | database |
| `BNET_CLIENT_ID`, `BNET_CLIENT_SECRET` | yes | Battle.net API |
| `CORS_ORIGINS` | yes in production | comma-separated origins allowed to call the API |
| `ADMIN_TOKEN` | no | enables the admin endpoints (sent as `X-Admin-Token`); unset means they stay disabled |
| `TRUST_PROXY` | behind a proxy | read the client IP from `X-Forwarded-For` for rate limiting |
| `RATE_LIMIT_HEAVY`, `RATE_LIMIT_LIGHT` | no | requests per minute per IP |

The API uses your local `.env` database too, so a local run writes to that database.

## Tests

```
cd raiderz-forever-api
pip install -r requirements-dev.txt
pytest
```

The tests use an in-memory SQLite database and a mocked Blizzard API, so they need no credentials.

## Deploying

The UI is static and works on GitHub Pages (it uses hash routes, so refreshing is fine). The API runs anywhere that can run `uvicorn app.main:app`, for example Render's free tier.

- Build the UI with `VITE_API_BASE_URL` pointing at the deployed API.
- Set `CORS_ORIGINS` on the API to the UI's origin, with no path (`https://name.github.io`).
- Set `TRUST_PROXY=1` on a host that sits behind a proxy.
- `GET /api/forever/health` is a cheap endpoint for uptime checks.

`base` in `raiderz-forever-ui/vite.config.ts` is `/raiderz-forever/` for production builds. Change it if the repository has another name.

## Contributing

Contributions are welcome. The score config is the part that benefits most from outside eyes: the targets, stat priorities and hit caps in `forever_table.json` are estimates, and players who know their class can improve them.

Good things to work on:

- **Targets and priorities** per spec in [`forever_table.json`](raiderz-forever-api/app/config/forever_table.json). If you change a value, say where it comes from (in-game numbers, a guide, or measurements from real characters).
- **Hit, expertise and defense caps.** The expertise cap is still a guess.
- **The scoring math** in [`score_service.py`](raiderz-forever-api/app/score_service.py), for example tank avoidance or dual wield white hit.
- **Calibration** against real data (`python -m app.calibrate`).
- Translations in `raiderz-forever-ui/src/i18n/translations.ts`.

To send a change:

1. Fork the repo and create a branch.
2. Run `pytest` in `raiderz-forever-api` and `npm run build` in `raiderz-forever-ui`.
3. For scoring changes, add or update a test in `raiderz-forever-api/tests/test_score.py`.
4. Open a pull request and describe what changed and why.

Bug reports and ideas can go in the issues.

## Notes

This project is not affiliated with or endorsed by Blizzard Entertainment. World of Warcraft is a trademark of Blizzard Entertainment.

## License

MIT, see [LICENSE](LICENSE).
