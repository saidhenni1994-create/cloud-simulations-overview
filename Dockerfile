FROM python:3.12-slim
WORKDIR /app
COPY --chmod=0444 ops.py .
USER 10001:10001
EXPOSE 8000
CMD ["python", "-B", "ops.py", "--host", "0.0.0.0"]
