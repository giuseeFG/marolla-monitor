# Dockerfile per AWS Lambda con Playwright
FROM mcr.microsoft.com/playwright/python:v1.40.0-jammy

# Installa aws-lambda-ric per il runtime Lambda
RUN pip install awslambdaric

# Crea directory di lavoro
WORKDIR /var/task

# Copia requirements e installa dipendenze
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Installa browser Chromium per Playwright
RUN playwright install chromium
RUN playwright install-deps chromium

# Copia il codice della Lambda
COPY lambda_playwright.py .

# Ottimizzazioni per ridurre dimensioni immagine
RUN apt-get autoremove -y && \
    apt-get clean && \
    rm -rf /var/lib/apt/lists/* /tmp/* /var/tmp/*

# Rimuovi cache pip
RUN pip cache purge

# Configurazione per AWS Lambda (font/cache in /tmp per evitare errori in Lambda)
ENV LAMBDA_TASK_ROOT=/var/task
ENV LAMBDA_RUNTIME_DIR=/var/runtime
ENV FONTCONFIG_PATH=/tmp
ENV XDG_CACHE_HOME=/tmp
ENV TMPDIR=/tmp
RUN mkdir -p /tmp/fonts /tmp/cache && chmod -R 1777 /tmp

# Entry point per AWS Lambda
ENTRYPOINT [ "/usr/bin/python3", "-m", "awslambdaric" ]

# Handler function
CMD [ "lambda_playwright.lambda_handler" ]