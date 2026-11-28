# LabelLens frontend

The Vite entry mounts the NutriAI shell and lazy-loads Label Scanning on its own route. Shared tokens and food page styles live under `../food/frontend/src/styles`. The React label workspace lives under `src/`.

Run the unified startup script from the project root to use the production build. For frontend development, keep that gateway running and run `npm run dev` from this directory. Vite proxies the same-origin API, media and sample paths to the gateway. Set `LABELLENS_DEV_GATEWAY` if using a different gateway port.

Use `npm test`, `npm run lint` and `npm run build` here.
