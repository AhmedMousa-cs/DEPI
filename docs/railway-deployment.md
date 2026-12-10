# Deploy NEXUS on Railway

This setup serves the frontend and API from one public service, with a separate
worker and Railway PostgreSQL service.

## 1. Create the database

In Railway, create a project and add a PostgreSQL service. No public database
networking is needed. The app uses ordinary PostgreSQL tables and does not
require enabling the `vector` extension.

## 2. Deploy the API and frontend

Connect the GitHub repository as a Railway service. Set the service name to
`api`, keep the repository root as its root directory, and deploy. The root
`Dockerfile` and `railway.toml` configure the API, run Alembic migrations, and
serve the frontend at `/`.

Set these API service variables in Railway:

| Variable | Value |
| --- | --- |
| `DATABASE_URL` | `${{Postgres.DATABASE_URL}}` (use the database service's exact name) |
| `JWT_SECRET` | A unique, randomly generated secret of at least 32 characters |
| `GROQ_API_KEY` | Your Groq API key (needed for AI features) |

Railway supplies `PORT`; the app binds to it. Generate a public domain for the
API service. The frontend uses the same origin automatically.

## 3. Deploy the worker

Add a second service from the same repository and name it `worker`. Keep the
repository root as its root directory so it uses the root Dockerfile. In the
worker's Settings, set the Start Command to:

```sh
python -m app.worker
```

Set the same `DATABASE_URL`, `JWT_SECRET`, and `GROQ_API_KEY` variables on the
worker. It does not need a public domain.

## 4. Verify

Open the API service's public domain. The NEXUS sign-in page should load. The
health endpoint is `/health` and should return `{"status":"ok"}`. The app
does not have public signup. To create demo users, run `python -m app.seed`
once in a Railway shell attached to the API service. Demo credentials are in
`backend/app/seed.py`; change those passwords before using this deployment
outside a private demo.

Keep secrets in Railway Variables. Do not commit them to `.env`, `railway.toml`,
or the repository.
