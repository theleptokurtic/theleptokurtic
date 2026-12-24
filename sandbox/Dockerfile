# The locked container for AI-written strategies. Built from trusted repo code only; the strategy is mounted
# read-only when it runs. See leptokurtic/lockbox.py.
ARG BASE=python:3.12-slim-bookworm
FROM ${BASE}
WORKDIR /app
COPY sandbox/requirements.lock ./
RUN python -m pip install --no-cache-dir --require-hashes --only-binary :all: -r requirements.lock
COPY leptokurtic ./leptokurtic
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=/app HOME=/tmp
USER 65534:65534
ENTRYPOINT ["python", "-m", "leptokurtic.cli", "lock", "run", "--strategy", "/job/strategy.py", "--inputs", "/inputs"]
