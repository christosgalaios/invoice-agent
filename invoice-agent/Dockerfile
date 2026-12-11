# The agent: the Microsoft 365 Agents SDK host plus the invoice chain.
# Build context is the repository root (see docker-compose.yml).
FROM python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app

COPY invoice-agent/src/requirements.txt /app/invoice-agent/src/requirements.txt
RUN pip install --no-cache-dir -r /app/invoice-agent/src/requirements.txt

# The chain resolves files/, template.xlsx, golden/recorded and output/ from the repository root, /app.
COPY invoice-agent/src /app/invoice-agent/src
COPY golden/recorded /app/golden/recorded
COPY files /app/files
COPY template.xlsx /app/template.xlsx

RUN useradd --create-home agent && mkdir -p /app/output && chown agent /app/output
USER agent

WORKDIR /app/invoice-agent/src
EXPOSE 3978
CMD ["python", "app.py"]
