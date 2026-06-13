FROM python:3.12-slim

WORKDIR /app

# CPU-only torch keeps the image lean; then the rest of the stack.
COPY requirements.txt .
RUN pip install --no-cache-dir --index-url https://download.pytorch.org/whl/cpu torch==2.5.1 \
 && pip install --no-cache-dir -r requirements.txt

COPY . .

EXPOSE 8000 8501

# Default: run the operator UI. Override CMD to run the API instead:
#   docker run ... uvicorn claims.api:app --host 0.0.0.0 --port 8000
CMD ["streamlit", "run", "ui/streamlit_app.py", "--server.address=0.0.0.0", "--server.port=8501"]
