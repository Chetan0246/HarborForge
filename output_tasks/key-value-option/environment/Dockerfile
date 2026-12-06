FROM python:3.12-slim

ARG CLICK_COMMIT=cf19179e8e2fd54c601378cec9e0d21bb12b6fb1
ENV CLICK_COMMIT=${CLICK_COMMIT}

COPY wheelhouse /tmp/wheels
RUN python -m pip install --no-index --find-links=/tmp/wheels --no-cache-dir \
        setuptools wheel flit_core pytest \
    && rm -rf /tmp/wheels

COPY git /usr/local/bin/git
COPY less /usr/local/bin/less
RUN chmod +x /usr/local/bin/git /usr/local/bin/less

COPY click-8.5.1.tar.gz /tmp/click-8.5.1.tar.gz
RUN mkdir -p /app \
    && tar -xzf /tmp/click-8.5.1.tar.gz -C /app \
    && rm /tmp/click-8.5.1.tar.gz

WORKDIR /app
RUN python -m pip install --no-index --no-deps --no-build-isolation --no-cache-dir -e .

ENV PYTHONUNBUFFERED=1
