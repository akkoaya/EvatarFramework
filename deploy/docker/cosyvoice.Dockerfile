FROM pytorch/pytorch:2.3.1-cuda12.1-cudnn8-runtime
ARG COSYVOICE_REVISION=074ca6dc9e80a2f424f1f74b48bdd7d3fea531cc
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 \
    PIP_INDEX_URL=https://mirrors.aliyun.com/pypi/simple \
    PIP_EXTRA_INDEX_URL= \
    PIP_RETRIES=12 \
    PIP_RESUME_RETRIES=30 \
    PIP_TIMEOUT=900 \
    DS_BUILD_OPS=0 \
    PYTHONPATH=/app/src:/opt/CosyVoice:/opt/CosyVoice/third_party/Matcha-TTS
RUN sed -i 's|http://archive.ubuntu.com/ubuntu|https://mirrors.aliyun.com/ubuntu|g; s|http://security.ubuntu.com/ubuntu|https://mirrors.aliyun.com/ubuntu|g' /etc/apt/sources.list && \
    apt-get -o Acquire::Retries=3 update && \
    apt-get -o Acquire::Retries=3 install -y --no-install-recommends git ffmpeg build-essential && \
    rm -rf /var/lib/apt/lists/*
RUN git clone --filter=blob:none https://github.com/FunAudioLLM/CosyVoice.git /opt/CosyVoice && \
    git -C /opt/CosyVoice checkout "$COSYVOICE_REVISION" && \
    git -C /opt/CosyVoice submodule update --init --recursive
RUN sed -i '/aiinfra\.pkgs\.visualstudio\.com/d; /^deepspeed==/d; /^tensorrt-cu12/d' /opt/CosyVoice/requirements.txt && \
    printf 'setuptools<81\n' > /tmp/build-constraints.txt && \
    PIP_CONSTRAINT=/tmp/build-constraints.txt python -m pip install -r /opt/CosyVoice/requirements.txt && \
    rm /tmp/build-constraints.txt
WORKDIR /app
COPY pyproject.toml ./
COPY src/ ./src/
RUN python -m pip install --no-cache-dir "fastapi>=0.115,<1" "uvicorn>=0.30,<1" "numpy>=1.26,<2"
CMD ["python", "-m", "uvicorn", "evatar_framework.workers.cosyvoice:app", "--host", "0.0.0.0", "--port", "9002"]
