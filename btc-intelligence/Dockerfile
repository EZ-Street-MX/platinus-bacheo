FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY btcintel btcintel
COPY web web
ENV BTCI_HOST=0.0.0.0
EXPOSE 8000
CMD ["python", "-m", "btcintel"]
