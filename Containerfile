FROM registry.access.redhat.com/ubi10/python-314-minimal:latest

LABEL name="pairwise" \
      summary="Pairwise test configuration generator" \
      org.opencontainers.image.source="https://github.com/azgabur/Pairwise"

COPY --chown=1001:0 pyproject.toml README.md LICENSE /tmp/pairwise/
COPY --chown=1001:0 src/ /tmp/pairwise/src/
RUN pip install --no-cache-dir /tmp/pairwise && rm -rf /tmp/pairwise

ENTRYPOINT ["pairwise"]
CMD ["--help"]
