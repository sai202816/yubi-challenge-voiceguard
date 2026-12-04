FROM python:3.12.7-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 DATABASE_URL=sqlite:///./voiceguard.db
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY pytest.ini .
COPY src ./src
COPY tests ./tests
# Default: run the full test suite + benchmark end-to-end (a few seconds). Override CMD to serve the API.
CMD ["sh", "-c", "python -m pytest -q && python -m src.eval.run"]
