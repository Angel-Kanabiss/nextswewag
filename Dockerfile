FROM mcr.microsoft.com/playwright/python:v1.62.0-noble
WORKDIR /app
ENV PYTHONUNBUFFERED=1 HOME=/home/pwuser
COPY requirements.txt ./
RUN python -m pip install --no-cache-dir -r requirements.txt
COPY main.py check.py ./
USER pwuser
RUN python -B check.py
RUN python -c "from playwright.sync_api import sync_playwright; p=sync_playwright().start(); b=p.chromium.launch(); print(b.version); b.close(); p.stop()"
CMD ["python", "-B", "main.py"]
