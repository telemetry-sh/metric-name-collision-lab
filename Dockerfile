FROM debian:bookworm-slim

RUN apt-get update \
    && apt-get install --yes --no-install-recommends \
        basex \
        ca-certificates \
        curl \
        make \
        python3 \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

COPY Makefile ./
COPY model ./model
COPY public ./public
COPY service ./service
COPY tests ./tests

ENV BASEX_BIN=basex \
    PORT=3000 \
    PYTHONUNBUFFERED=1

RUN make check

EXPOSE 3000

HEALTHCHECK --interval=10s --timeout=3s --start-period=5s --retries=3 \
    CMD curl --fail --silent http://127.0.0.1:3000/healthz || exit 1

CMD ["python3", "-m", "service.server"]
