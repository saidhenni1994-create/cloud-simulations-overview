FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN --mount=type=secret,id=pip_ca,mode=0444 if [ -r /run/secrets/pip_ca ]; then export PIP_CERT=/run/secrets/pip_ca; fi; pip install --no-cache-dir -r requirements.txt && mkdir /data && chown 10001:10001 /data
COPY --chmod=0444 app.py dashboard.html ./
ENV BOOKING_DB=/data/appointments.db MONITOR_DB=/data/monitor.db
USER 10001:10001
EXPOSE 8000
HEALTHCHECK CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/', timeout=3)"
CMD ["uvicorn", "app:app", "--host", "0.0.0.0", "--port", "8000", "--no-access-log"]
