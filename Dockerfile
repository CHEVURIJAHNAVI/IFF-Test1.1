FROM node:22-alpine AS frontend
WORKDIR /build
COPY app/frontend/package*.json ./
RUN npm ci
COPY app/frontend/ ./
RUN npm run build

FROM python:3.12-slim
WORKDIR /srv/app/backend
COPY app/backend/requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt
COPY app/backend/app ./app
COPY app/backend/alembic.ini ./alembic.ini
COPY app/backend/migrations ./migrations
COPY app/data/uc02_state2.db /srv/app/data/uc02_state2.db
COPY app/data/processed /srv/app/data/processed
COPY app/docs /srv/app/docs
COPY IFF_UC02_State2_Synthetic_Data /srv/IFF_UC02_State2_Synthetic_Data
COPY --from=frontend /build/dist /srv/app/frontend/dist
ENV PYTHONUNBUFFERED=1
EXPOSE 8000
CMD ["sh", "-c", "exec uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000}"]
