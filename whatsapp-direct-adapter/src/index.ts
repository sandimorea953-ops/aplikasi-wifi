/**
 * BICONNECT M29 - WhatsApp Direct Adapter Entry Point
 */
import { loadConfig } from './config.ts';
import { AdapterServer } from './server.ts';
import pino from 'pino';

const logger = pino({
  level: process.env.BICONNECT_DIRECT_ADAPTER_LOG_LEVEL ?? 'info',
  base: { service: 'biconnect-direct-adapter' },
  redact: {
    paths: ['req.headers.authorization', 'req.headers.x-service-auth', 'password', 'token', 'secret'],
    censor: '[REDACTED]',
  },
});

async function main(): Promise<void> {
  const config = loadConfig();
  const server = new AdapterServer(config);
  let stopping: Promise<void> | undefined;

  const shutdown = (signal: NodeJS.Signals): void => {
    if (stopping) return;
    logger.info({ signal }, 'Graceful shutdown started');
    stopping = server.stop()
      .then(() => logger.info({ signal }, 'Graceful shutdown complete'))
      .catch((error: unknown) => {
        logger.error({ err: error, signal }, 'Graceful shutdown failed');
        process.exitCode = 1;
      });
  };
  process.once('SIGINT', shutdown);
  process.once('SIGTERM', shutdown);

  await server.start();
  logger.info(
    { host: config.host, port: config.port, mode: config.mode },
    'Direct adapter started',
  );
}

main().catch((err) => {
  logger.fatal({ err }, 'Direct adapter startup failed');
  process.exit(1);
});
