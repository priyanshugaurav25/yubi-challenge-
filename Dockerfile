FROM python:3.12.8-slim-bookworm
WORKDIR /app
COPY src/ ./src/
COPY sample/ ./sample/
ENV PYTHONPATH=/app/src PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
CMD ["python", "-m", "yubi_challenge.cli", "--bond", "sample/bond.json", "--curve", "sample/curve.json", "--demand-csv", "sample/demand.csv", "--output", "output.json"]
