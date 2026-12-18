FROM python:3.11-slim

WORKDIR /app

COPY API_Central/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY API_Central ./API_Central

ENV PORT=8000
ENV CENTRAL_INTERNAL_URL=http://central:8001

EXPOSE 8000

CMD ["python", "-u", "API_Central/API_Central.py"]
