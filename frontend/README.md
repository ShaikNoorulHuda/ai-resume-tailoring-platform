# Career Intel frontend

Next.js 16 / React 19 app for Career Intel. Setup, provider configuration and checks are in the [root README](../README.md).

```bash
npm run dev        # http://localhost:3000, talks to the backend at BACKEND_URL (default http://localhost:8000)
npm test           # vitest
npm run test:e2e   # Playwright: starts its own backend (port 8123) and production build (port 3123)
```

All browser requests go through the route handlers in `src/app/api/`, which forward to the FastAPI backend with the session cookie. Server components read from the backend with `serverGet` in `src/lib/api.ts`.
