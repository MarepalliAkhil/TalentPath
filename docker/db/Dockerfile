# Local development database: the same postgres:16-alpine image as before, plus pgvector for HIRA's
# knowledge search (Prompt 8). Built from source because the Alpine image has no pgvector package.
# Keeping the Alpine base keeps the existing data volume readable (same collation library).
FROM postgres:16-alpine

ARG PGVECTOR_VERSION=v0.8.0

RUN apk add --no-cache --virtual .pgvector-build git build-base \
    && git clone --branch "${PGVECTOR_VERSION}" --depth 1 https://github.com/pgvector/pgvector.git /tmp/pgvector \
    && cd /tmp/pgvector \
    && make with_llvm=no OPTFLAGS="" \
    && make with_llvm=no install \
    && cd / \
    && rm -rf /tmp/pgvector \
    && apk del .pgvector-build
