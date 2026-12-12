# FUD FORGE - Server Deployment (Railway / VPS Docker)
# Ek hi container me: Next.js web panel (PORT) + Telegram bot (python3 telegram_bot.py)
# Bot local API ko http://127.0.0.1:PORT/api/perfect aur /api/native se baat karta hai.
FROM node:20-bookworm-slim

# Python, JDK, apktool deps aur tools
RUN apt-get update && apt-get install -y \
    python3 \
    python3-pip \
    python3-venv \
    wget \
    unzip \
    zip \
    libstdc++6 \
    libtinfo6 \
    && (apt-get install -y openjdk-21-jre-headless || apt-get install -y default-jre-headless) \
    && ln -sfn "$(ls -d /usr/lib/jvm/java-21-openjdk-amd64 2>/dev/null || echo /usr/lib/jvm/default-java)" /opt/java-home \
    && rm -rf /var/lib/apt/lists/*

# apktool (GitHub release jar + chhota wrapper script)
RUN wget -q https://github.com/iBotPeaches/Apktool/releases/download/v2.11.0/apktool_2.11.0.jar -O /usr/local/bin/apktool.jar \
    && printf '#!/bin/sh\nexec java -jar /usr/local/bin/apktool.jar "$@"\n' > /usr/local/bin/apktool \
    && chmod +x /usr/local/bin/apktool

# Android build-tools 36 + platform 36 (apksigner + aapt2 + zipalign) via sdkmanager
ENV JAVA_HOME=/opt/java-home
ENV ANDROID_SDK_ROOT=/opt/android-sdk
RUN wget -q https://dl.google.com/android/repository/commandlinetools-linux-11076708_latest.zip -O /tmp/cmdtools.zip \
    && mkdir -p /opt/android-sdk/cmdline-tools \
    && unzip -q /tmp/cmdtools.zip -d /opt/android-sdk/cmdline-tools \
    && mv /opt/android-sdk/cmdline-tools/cmdline-tools /opt/android-sdk/cmdline-tools/latest \
    && yes | /opt/android-sdk/cmdline-tools/latest/bin/sdkmanager --licenses >/dev/null 2>&1 || true
RUN /opt/android-sdk/cmdline-tools/latest/bin/sdkmanager "build-tools;36.0.0" "platforms;android-36" \
    && ln -sf /opt/android-sdk/build-tools/36.0.0/apksigner /usr/local/bin/apksigner \
    && ln -sf /opt/android-sdk/build-tools/36.0.0/aapt2 /usr/local/bin/aapt2 \
    && ln -sf /opt/android-sdk/build-tools/36.0.0/zipalign /usr/local/bin/zipalign

# Android NDK (Ghost/native builder ke liye aarch64 clang)
ENV ANDROID_NDK_ROOT=/opt/android-sdk/ndk/27.0.12077973
RUN /opt/android-sdk/cmdline-tools/latest/bin/sdkmanager "ndk;27.0.12077973" \
    && printf '#!/bin/sh\nexec /opt/android-sdk/ndk/27.0.12077973/toolchains/llvm/prebuilt/linux-x86_64/bin/aarch64-linux-android21-clang "$@"\n' > /usr/local/bin/aarch64-linux-android-clang \
    && chmod +x /usr/local/bin/aarch64-linux-android-clang \
    || echo "NDK install fail - Ghost mode server par band rahega, Classic chalega"

ENV PATH=$JAVA_HOME/bin:/opt/android-sdk/cmdline-tools/latest/bin:/opt/android-sdk/build-tools/36.0.0:$PATH

# Verify tools (fail ho to bhi build aage badhe)
RUN java -version || echo "java check failed" \
    && apktool --version || echo "apktool check failed" \
    && (apksigner --version || echo "apksigner check failed") \
    && (aapt2 version || echo "aapt2 check failed") \
    && (aarch64-linux-android-clang --version >/dev/null 2>&1 || echo "clang check failed - Ghost band rahega") \
    && python3 --version

WORKDIR /app

# Pehle package files (cache ke liye)
COPY package.json pnpm-lock.yaml* pnpm-workspace.yaml* .npmrc* ./

# pnpm install
RUN npm install -g pnpm@latest && pnpm install --frozen-lockfile

# Baaki poora app
COPY . .

# Telegram bot ki python deps
RUN pip install --break-system-packages -r telegram_bot_requirements.txt || pip install --break-system-packages python-telegram-bot aiohttp

# Next.js build
RUN pnpm build || (echo "Build failed, trying with --allow-build" && pnpm exec next build)

EXPOSE 3000
ENV NODE_ENV=production
ENV TMPDIR=/tmp
# Stable signature ke liye fixed keystore path (container ke andar persist; redeploy par reset hoga)
ENV FUD_KEYSTORE=/tmp/fud_debug.keystore

HEALTHCHECK --interval=30s --timeout=10s --start-period=30s CMD wget -q -O- http://localhost:${PORT:-8765}/ || exit 1

# Web panel (background) + Telegram bot (foreground)
CMD ["sh", "-c", "pnpm exec next start -p ${PORT:-8765} -H 0.0.0.0 & FUD_API_URL=http://127.0.0.1:${PORT:-8765} python3 telegram_bot.py"]
