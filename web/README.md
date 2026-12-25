# MacroSignal

Run the dashboard against the committed public snapshots with Node 24.

```sh
npm ci
npm run dev
```

For a production check, run these commands in this directory.

```sh
npm run lint
npm test
npm run build
npx playwright install --only-shell chromium
npm run test:e2e
npm run preview
```

The production build verifies the report archive and snapshot dates before writing `dist/editorial-input.json`. To run the browser checks on an existing deployment, set `TEST_SITE` to its root URL. The tests use the browser's own request routing to simulate failures.

The app uses hash links so deep links work on GitHub Pages. The server only needs to serve static files at the domain root. No API keys, remote fonts or external chart service are required.

See the [evidence workflow](../docs/evidence-workflow.md) for the collection and AI handoff.
