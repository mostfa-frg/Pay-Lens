FROM python:3.12-slim
WORKDIR /service
COPY requirements.lock .
RUN python -m pip install --no-cache-dir -r requirements.lock
COPY app app
USER 10001
CMD ["python","-m","uvicorn","app.main:app","--host","0.0.0.0","--port","8000","--no-access-log"]
