FROM python:3.11-slim
WORKDIR /service
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt && useradd --create-home replication
COPY app/ app/
USER replication
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
