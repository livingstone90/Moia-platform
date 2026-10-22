# One image for both services; docker-compose picks the command.
FROM python:3.12-slim

RUN apt-get update && apt-get install -y --no-install-recommends tesseract-ocr ffmpeg \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY pyproject.toml README.md ./
COPY ledger ./ledger
RUN pip install --no-cache-dir ".[dashboard,postgres]"
COPY dashboard ./dashboard
COPY data ./data
COPY scripts ./scripts
COPY .streamlit ./.streamlit

EXPOSE 8000 8501
CMD ["uvicorn", "ledger.api.main:app", "--host", "0.0.0.0", "--port", "8000"]
