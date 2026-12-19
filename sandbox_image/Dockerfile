FROM python:3.12-slim

RUN pip install --no-cache-dir pandas numpy streamlit

RUN useradd -m sandboxuser

USER sandboxuser

WORKDIR /workspace