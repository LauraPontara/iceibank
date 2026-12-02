FROM python:3.12-slim
WORKDIR /app

# Dependencias primeiro: a camada so e refeita quando o requirements.txt muda
COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

COPY src ./src

# Estado e logs ficam no volume, para sobreviver quando o container e recriado.
# PYTHONUNBUFFERED faz os prints aparecerem na hora no docker compose logs.
ENV DATA_DIR=/dados \
    PYTHONUNBUFFERED=1
VOLUME /dados

CMD ["python", "src/main.py"]
