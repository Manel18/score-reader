# The score reader's container: README.md, "As a service".
FROM python:3.13-slim

COPY requirements.txt /tmp/
# The user has a fixed number because the shared folder is a volume, which outlives the image.
RUN pip install --no-cache-dir --no-compile --only-binary :all: -r /tmp/requirements.txt \
    && rm /tmp/requirements.txt \
    && useradd --system --uid 990 --no-create-home reader \
    && install -d -o reader /run/score-reader

WORKDIR /reader
COPY read_piece.py serve.py ./
COPY scorereader scorereader

USER reader
CMD ["python", "-I", "serve.py"]
