FROM python:3.11-slim
WORKDIR /service
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt && useradd --create-home registry
COPY app/ app/
USER registry
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
