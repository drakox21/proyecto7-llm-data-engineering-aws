FROM python:3.12-slim AS build
RUN python -m venv /opt/venv && /opt/venv/bin/pip install --no-cache-dir 'boto3>=1.34,<2' 'pypdf==5.9.0'
FROM python:3.12-slim
COPY --from=build /opt/venv /opt/venv
ENV PATH=/opt/venv/bin:$PATH PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app
COPY pipeline.py indexer.py etl.py token_chunking.py processor_lambda.py lifecycle_indexer.py test_etl.py /app/
RUN python -m unittest test_etl && python -m py_compile /app/pipeline.py /app/indexer.py /app/processor_lambda.py /app/lifecycle_indexer.py && useradd --uid 10001 --create-home appuser
USER 10001
ENTRYPOINT ["python", "/app/pipeline.py"]
CMD ["process"]

