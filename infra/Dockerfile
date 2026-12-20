FROM node:22-alpine
WORKDIR /app
ENV NODE_ENV=production HOST=0.0.0.0 PORT=8131
COPY --chown=node:node apps/api ./apps/api
COPY --chown=node:node apps/web ./apps/web
COPY --chown=node:node packages ./packages
USER node
EXPOSE 8131
HEALTHCHECK --interval=30s --timeout=5s --start-period=10s CMD node -e "fetch('http://127.0.0.1:8131/api/health').then(r=>{if(!r.ok)process.exit(1)}).catch(()=>process.exit(1))"
CMD ["node", "apps/api/server.mjs"]
