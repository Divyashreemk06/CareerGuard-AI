FROM python:3.13.7-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PORT=8000

WORKDIR /app/backend

COPY backend/requirements-prod.txt /app/backend/requirements-prod.txt
RUN pip install --no-cache-dir --upgrade pip \
    && pip install --no-cache-dir -r /app/backend/requirements-prod.txt

COPY ml_models /app/ml_models
COPY backend/app /app/backend/app

# Fail build if required ML artifacts or metadata are missing from build context
RUN test -f /app/ml_models/final_svm_model.pkl \
    && test -f /app/ml_models/decision_threshold.pkl \
    && test -f /app/ml_models/model_metadata.json

RUN addgroup --system appgroup \
    && adduser --system --ingroup appgroup appuser \
    && chown -R appuser:appgroup /app

USER appuser

EXPOSE 8000

CMD ["sh", "-c", "uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000} --workers 1"]
