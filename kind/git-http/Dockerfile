FROM python:3.13-slim-bookworm@sha256:f0fa218d5b06f9b9235024fa061cde2cb141f726de52134471053d2d9b5324a3
RUN apt-get update && apt-get install -y --no-install-recommends git && rm -rf /var/lib/apt/lists/*
RUN git config --system --add safe.directory /git/demo.git
COPY server.py /git-fixture/server.py
USER 10001:10001
CMD ["python", "/git-fixture/server.py"]
