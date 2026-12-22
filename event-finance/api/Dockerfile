FROM python:3.13-slim
WORKDIR /app
COPY pyproject.toml ./
COPY tally ./tally
RUN pip install --no-cache-dir .
# Bake the demo database and receipt images into the image. A public demo then starts
# fast and goes back to a clean event whenever the host restarts the container.
RUN python -m tally.seed --reset --demo-activity 90
EXPOSE 8000
CMD ["sh", "-c", "uvicorn tally.main:app --host 0.0.0.0 --port ${PORT:-8000}"]
