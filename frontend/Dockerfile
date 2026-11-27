# ------------------------------------------------------------------------------
# Angular Development & Build Dockerfile
# ------------------------------------------------------------------------------
FROM node:20-alpine

WORKDIR /app

# Install Angular CLI globally
RUN npm install -g @angular/cli

# Copy package files if they exist (will be generated when initializing Angular)
COPY package*.json ./

# Install project dependencies
RUN if [ -f package.json ]; then npm install; fi

# Copy application source
COPY . .

# Expose default Angular development server port
EXPOSE 4200

# Start Angular development server accessible externally
CMD ["sh", "-c", "if [ -f package.json ]; then ng serve --host 0.0.0.0 --port 4200 --poll 2000; else echo 'Angular project not yet initialized. Run ng new in frontend directory.'; tail -f /dev/null; fi"]
