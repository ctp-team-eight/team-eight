# MedAid as one container: FastAPI serves the API and the built React site from one address.
#
#   docker build -t medaid .
#   docker run -p 8000:8000 -e MEDAID_COOKIE_SECURE=false medaid    # then open http://localhost:8000
#
# On Render, PORT is set by the platform and the site is HTTPS, so the cookie stays Secure.

# ---- 1. Build the website
FROM node:24-slim AS web
WORKDIR /src/frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
RUN npm run build

# ---- 2. Compile the C++ engine into a wheel
FROM python:3.12-slim AS engine
RUN apt-get update \
    && apt-get install -y --no-install-recommends build-essential cmake \
    && rm -rf /var/lib/apt/lists/*
COPY engine/ /src/engine/
RUN pip wheel --no-cache-dir /src/engine -w /wheels

# ---- 3. The app that runs
FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    MEDAID_COOKIE_SECURE=true \
    PORT=8000
WORKDIR /app

COPY --from=engine /wheels /wheels
COPY backend/requirements.txt /tmp/requirements.txt
# requirements.txt installs the engine from ../engine; here the compiled wheel replaces that line.
RUN pip install --no-cache-dir /wheels/*.whl \
    && grep -v '^-e' /tmp/requirements.txt > /tmp/requirements-docker.txt \
    && pip install --no-cache-dir -r /tmp/requirements-docker.txt \
    && rm -rf /wheels /tmp/requirements*.txt

COPY backend/ backend/
COPY database/ database/
COPY --from=web /src/frontend/dist frontend/dist

RUN useradd --create-home medaid && chown -R medaid /app/database
USER medaid

EXPOSE 8000
WORKDIR /app/backend
# SQLite resets on startup. With DATABASE_URL, PostgreSQL is initialized once.
CMD ["sh", "-c", "python ../database/seeds/seed_demo.py && exec uvicorn app.main:app --host 0.0.0.0 --port ${PORT}"]
