FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /srv
ARG WITH_ML=1
COPY backend/requirements.txt backend/requirements-ml.txt ./backend/
RUN pip install --no-cache-dir -r backend/requirements.txt \
 && if [ "$WITH_ML" = "1" ]; then pip install --no-cache-dir torch --index-url https://download.pytorch.org/whl/cpu; fi
COPY backend ./backend
COPY ml ./ml
WORKDIR /srv/backend
ENV DATA_DIR=/data
VOLUME /data
EXPOSE 8000
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
