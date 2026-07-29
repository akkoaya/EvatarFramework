FROM python:3.11.13-slim-bookworm
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app
COPY pyproject.toml ./
COPY src/ ./src/
ADD --checksum=sha256:fbfc385b98d730080e1b12dc94c604be3867e4fb7bd6b15b830eb33cbf390111 \
    https://files.pythonhosted.org/packages/e0/ac/88b4e1ce614ddebe2484e95cad4b19d7db24f3b489d04f9877667cb48ccb/sherpa_onnx-1.13.4-cp311-cp311-manylinux2014_x86_64.manylinux_2_17_x86_64.whl \
    /tmp/wheels/sherpa_onnx-1.13.4-cp311-cp311-manylinux2014_x86_64.manylinux_2_17_x86_64.whl
ADD --checksum=sha256:367aa06cee90b3fd7959d4e071d6fc821710b859af399b4987e5c3119ee6ae2a \
    https://files.pythonhosted.org/packages/41/be/38c57721d71ee74d984b1ca21720a8ca8477d6d341026af24ff658866ef9/sherpa_onnx_core-1.13.4-py3-none-manylinux2014_x86_64.whl \
    /tmp/wheels/sherpa_onnx_core-1.13.4-py3-none-manylinux2014_x86_64.whl
RUN --mount=type=cache,target=/root/.cache/pip \
    python -m pip install /tmp/wheels/*.whl && \
    python -m pip install ".[asr-worker]" && \
    rm -rf /tmp/wheels
CMD ["python", "-m", "uvicorn", "evatar_framework.workers.paraformer:app", "--host", "0.0.0.0", "--port", "9001"]
