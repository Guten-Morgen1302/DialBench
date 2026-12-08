# DialBench judge image: tests, reproducibility check and the offline report. No network is needed at run time
# (dependencies are installed at build time; the mock model replaces any API call).
FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 MPLCONFIGDIR=/tmp/mpl
WORKDIR /app
COPY pyproject.toml README.md ./
COPY dialbench ./dialbench
COPY dialbench_web ./dialbench_web
RUN pip install --no-cache-dir -e ".[dev]"
COPY tests ./tests
COPY scripts ./scripts
COPY examples ./examples
CMD ["sh", "scripts/judge_run.sh"]
