FROM python:3.11-slim
ENV PYTHONPATH=/work/src PYTHONDONTWRITEBYTECODE=1
WORKDIR /work
COPY src src
EXPOSE 23580
CMD ["python3", "-m", "tickwire", "--state", "/state", "serve", "--host", "0.0.0.0", "--port", "23580"]
