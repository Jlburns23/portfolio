FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .
ENV HOST=0.0.0.0 DATA_DIR=/data AUTO_FETCH=1 PYTHONUNBUFFERED=1
CMD ["python", "server.py"]
