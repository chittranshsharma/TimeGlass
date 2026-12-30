FROM node:24.21.0-bookworm-slim@sha256:d6aa754f16b3197301076f047b5def2f02ea1dbbc2ca920407d46d7ec7f87b20 AS web
WORKDIR /web
RUN npm install --global pnpm@11.25.0
COPY package.json pnpm-workspace.yaml pnpm-lock.yaml ./
COPY apps/web/package.json ./apps/web/package.json
RUN pnpm install --frozen-lockfile
COPY apps/web ./apps/web
RUN mkdir -p src/timeglass && pnpm build

FROM python:3.12.14-slim-bookworm@sha256:392307d22300de8b5986851a12d9176dfc0fc073e65bf6523ebd7dcbeb23564e AS runner
WORKDIR /app
RUN pip install --no-cache-dir uv==0.13.3
COPY pyproject.toml uv.lock ./
COPY src ./src
COPY alembic.ini ./
RUN uv sync --frozen --no-dev
RUN useradd --uid 1000 --create-home timeglass && mkdir -p /data/artifacts && chown -R timeglass:timeglass /data
USER timeglass
ENV PATH="/app/.venv/bin:$PATH" TIMEGLASS_DATA_DIR=/data/artifacts
CMD ["python", "-m", "timeglass.execution", "--child"]

FROM runner AS verification
USER root
RUN uv pip install --python /app/.venv/bin/python pytest==9.1.1 pytest-asyncio==1.4.0
USER timeglass

FROM runner AS app
COPY --from=web /web/src/timeglass/web /app/web
ENV TIMEGLASS_WEB_DIR=/app/web
EXPOSE 8765
CMD ["uvicorn", "timeglass.api:create_app", "--factory", "--host", "0.0.0.0", "--port", "8765"]
