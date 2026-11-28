FROM apache/airflow:3.1.7

COPY --chown=airflow:root docker-requirements.txt /tmp/rbc-requirements.txt
RUN pip install --no-cache-dir "apache-airflow==3.1.7" -r /tmp/rbc-requirements.txt

COPY --chown=airflow:root src/rbc_pipeline /opt/airflow/rbc_pipeline
COPY --chown=airflow:root sql /opt/airflow/sql
ENV PYTHONPATH=/opt/airflow
ENV RBC_SQL_DIR=/opt/airflow/sql
