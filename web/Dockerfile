# HarborForge Live: build from the repo root
#   docker build -f web/Dockerfile -t harborforge-live . && docker run -p 7860:7860 harborforge-live
FROM python:3.12-slim
WORKDIR /srv
COPY web/requirements.txt /srv/web/requirements.txt
RUN pip install --no-cache-dir -r /srv/web/requirements.txt
COPY . /srv
ENV CLICK_PRISTINE=/srv/.cache/click-8.5.1 PYTHONUNBUFFERED=1
RUN python -c "import sys; sys.path.insert(0, 'web'); import verifier; verifier.ensure_pristine()"
RUN useradd -m app && chown -R app /srv
USER app
WORKDIR /srv/web
EXPOSE 7860
CMD ["sh", "-c", "uvicorn server:app --host 0.0.0.0 --port ${PORT:-7860}"]
