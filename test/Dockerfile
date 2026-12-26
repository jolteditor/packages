# What update.py needs, and Python for the server.
FROM debian:trixie-slim
RUN apt-get update && apt-get install --yes --no-install-recommends createrepo-c dpkg-dev gnupg python3 rpm && rm -r /var/lib/apt/lists/*
