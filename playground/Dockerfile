# Microsoft 365 Agents Playground: the Teams-like chat client from the Agents Toolkit,
# pointed at the agent container. No Microsoft 365 tenant or sign-in is needed.
FROM node:22-slim

RUN npm install --global @microsoft/m365agentsplayground@0.2.30 && npm cache clean --force \
 # The CLI tries to open a browser on start; there is none in a container, so make that a no-op.
 && printf '#!/bin/sh\nexit 0\n' > /usr/local/bin/xdg-open && chmod +x /usr/local/bin/xdg-open
USER node
EXPOSE 56150
# The playground shares the agent container's network (see docker-compose.yml), so each reaches the
# other on 127.0.0.1. The playground only accepts a loopback Host header, which is why a compose
# service name such as http://playground:56150 is refused.
CMD ["agentsplayground", "start", "--host", "0.0.0.0", "--port", "56150", "--channel-id", "msteams", \
     "--app-endpoint", "http://127.0.0.1:3978/api/messages", \
     "--service-url", "http://127.0.0.1:56150/_connector", "--disable-telemetry"]
