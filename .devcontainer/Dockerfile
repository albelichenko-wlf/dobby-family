FROM python:3.14.2-bookworm@sha256:bee107ebb973b658218ed57303beb7a8fd9f187dd574a740bc62bc88ea39b629

RUN python -m pip install --no-cache-dir uv==0.13.10 \
    && useradd --create-home --shell /bin/bash vscode

USER vscode
