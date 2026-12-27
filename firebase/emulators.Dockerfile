# Firebase emulators for local development only. They have no access control.
FROM node:26-bookworm-slim
RUN apt-get update \
  && apt-get install --yes --no-install-recommends openjdk-17-jre-headless \
  && rm -rf /var/lib/apt/lists/*
RUN npm install --global firebase-tools@14 \
  && firebase setup:emulators:firestore \
  && firebase setup:emulators:storage \
  && firebase setup:emulators:ui
WORKDIR /srv
CMD ["firebase", "emulators:start", "--project", "demo-leadflow", "--only", "auth,firestore,storage"]
