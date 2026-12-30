FROM node:22-alpine AS frontend
WORKDIR /build
COPY uc02-product-flow-explorer/frontend/package*.json ./
RUN npm ci
COPY uc02-product-flow-explorer/frontend/ ./
RUN npm run build

FROM python:3.12-slim
WORKDIR /srv/uc02-product-flow-explorer/backend
COPY uc02-product-flow-explorer/backend/requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt
COPY uc02-product-flow-explorer/backend/app ./app
COPY --from=frontend /build/dist ../frontend/dist
COPY uc02-data-foundation/data/demo /srv/uc02-data-foundation/data/demo
COPY uc02-data-foundation/data/extended /srv/uc02-data-foundation/data/extended
COPY uc02-data-foundation/docs/data_dictionary.md /srv/uc02-data-foundation/docs/data_dictionary.md
CMD ["sh", "-c", "exec uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000}"]
