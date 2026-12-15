# Scorer image for the frozen RN model (D39, D40). Pins Python and every package to the training .venv,
# so the joblib models load and predict exactly as in the RN final test.
# Build from the root of the sensor bundle (or the repo root):
#   docker build -t carpet-scorer:rn-d39 -f tools/sensor/Dockerfile .
FROM python:3.12.9-slim
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=/app/src TZ=UTC
WORKDIR /app
COPY requirements-sensor.txt .
RUN pip install --no-cache-dir -r requirements-sensor.txt
COPY src/carpet/__init__.py src/carpet/config.py src/carpet/windows.py src/carpet/features.py \
     src/carpet/realnet.py src/carpet/live.py src/carpet/models.py src/carpet/
COPY scripts/live_monitor.py scripts/score_flows.py scripts/
COPY models/rn_declaration.json models/rn_rf.joblib models/rn_xgb.joblib models/
# fail the build if the model does not load or its features differ from the declaration
RUN python -c "from carpet import live; b = live.load_model('rf'); print(b['name'], len(b['features']), 'features')"
ENTRYPOINT ["python", "scripts/live_monitor.py"]
CMD ["--help"]
