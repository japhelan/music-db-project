FROM python:3.12-slim

WORKDIR /app
ENV PYTHONPATH=/app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . ./interface

EXPOSE 8501

CMD ["streamlit", "run", "interface/app.py", "--server.address=0.0.0.0"]
