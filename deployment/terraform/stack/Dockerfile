# Build from a clean checkout with the backend image and verified RDS CA bundle.
ARG BACKEND_IMAGE=skill-share-api:local
FROM ${BACKEND_IMAGE}
USER root
COPY rds.pem /app/rds.pem
COPY start_api.py bootstrap.py /app/
RUN grep -Fq 'http://scanner:8000/scan' /app/checks.py \
    && sed -i 's,http://scanner:8000/scan,http://scanner.skillshare.internal:8000/scan,g' /app/checks.py \
    && python -c 'import ssl; ssl.create_default_context(cafile="/app/rds.pem")'
USER 10001:10001
