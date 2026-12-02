ARG PYTHON_IMAGE
FROM ${PYTHON_IMAGE}
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1
WORKDIR /app
COPY deploy/portal/requirements.txt .
COPY deploy/portal/wheelhouse /wheelhouse
RUN python -m pip install --no-cache-dir --no-index --find-links /wheelhouse --require-hashes -r requirements.txt
COPY catalog catalog
COPY dbaas dbaas
USER 65532:65532
ENTRYPOINT ["gunicorn", "--bind=0.0.0.0:8080", "--workers=2", "--worker-class=gthread", "--threads=4", "--no-control-socket", "--timeout=60", "dbaas.portal:create_application()"]
