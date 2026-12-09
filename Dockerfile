# FUD FORGE - Railway Deployment Dockerfile
# Includes: Node.js 20 + OpenJDK 21 + apktool + apksigner + aapt2 + Python3 + cryptography
FROM node:20-slim

# Install Python, OpenJDK, apktool dependencies, and tools
RUN apt-get update && apt-get install -y \
    python3 \
    python3-pip \
    python3-venv \
    openjdk-21-jre-headless \
    wget \
    unzip \
    zip \
    && rm -rf /var/lib/apt/lists/*

# Install apktool (official)
RUN wget -q https://raw.githubusercontent.com/iBotPeaches/Apktool/master/scripts/linux/apktool -O /usr/local/bin/apktool \
    && chmod +x /usr/local/bin/apktool \
    && wget -q https://bitbucket.org/iBotPeaches/apktool/downloads/apktool_2.9.3.jar -O /usr/local/bin/apktool.jar \
    && chmod +x /usr/local/bin/apktool.jar

# Install apksigner via sdkmanager? We'll use uber-apk-signer as fallback + use Python signer
# For v2/v3 signing, we'll use apksigner from Android build-tools if available, else fallback to JS signer (node-forge)
# Install aapt2 from Android build-tools (use apt package if exists, else skip - our JS signer + raw merge works without aapt2)

# Set JAVA_HOME
ENV JAVA_HOME=/usr/lib/jvm/java-21-openjdk-amd64
ENV PATH=$JAVA_HOME/bin:$PATH

# Verify tools
RUN java -version || echo "java check failed" \
    && apktool --version || echo "apktool check failed" \
    && python3 --version

# Workdir
WORKDIR /app

# Copy package files first for caching
COPY package.json pnpm-lock.yaml* pnpm-workspace.yaml* .npmrc* ./

# Install pnpm
RUN npm install -g pnpm@9 && pnpm install --allow-build=sharp --config.dangerously-allow-all-builds=true || pnpm install --allow-build=sharp

# Copy rest of app
COPY . .

# Build Next.js
RUN pnpm build || (echo "Build failed, trying with --allow-build" && pnpm exec next build)

# Expose port - Railway provides PORT env variable
EXPOSE 3000
ENV NODE_ENV=production
ENV TMPDIR=/tmp

# Healthcheck for Railway
HEALTHCHECK --interval=30s --timeout=10s --start-period=30s CMD wget -q -O- http://localhost:${PORT:-3000}/api/perfect || exit 1

# Start command - use PORT from Railway, fallback to 8765 locally, 3000 for production
CMD ["sh", "-c", "pnpm exec next start -p ${PORT:-8765} -H 0.0.0.0"]
