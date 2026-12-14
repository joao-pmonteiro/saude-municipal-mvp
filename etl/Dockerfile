FROM python:3.12-slim
WORKDIR /srv
COPY etl/requirements.txt etl/requirements.txt
RUN pip install --no-cache-dir -r etl/requirements.txt
COPY db db
COPY etl etl
WORKDIR /srv/etl
ENV TZ=America/Sao_Paulo
CMD ["python", "-m", "saude_etl", "agendar"]
