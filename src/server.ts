import { pathToFileURL } from "node:url";
import Fastify from "fastify";
import { AppError } from "./errors.ts";
import { registerRoutes } from "./routes/index.ts";

export function buildApp(opts: { logger?: boolean } = {}) {
  const app = Fastify({
    logger: opts.logger ?? true,
    // 线上在 nginx / 云负载后，保留真实来源 IP 供风控与限流使用
    trustProxy: true,
    bodyLimit: 64 * 1024,
  });

  app.setErrorHandler((error, request, reply) => {
    if (error instanceof AppError) {
      reply.status(error.status).send({ error: { code: error.code, message: error.message } });
      return;
    }
    request.log.error({ err: error }, "unhandled");
    reply.status(500).send({ error: { code: "INTERNAL", message: "服务暂时不可用，请稍后重试" } });
  });

  app.setNotFoundHandler((request, reply) => {
    reply.status(404).send({ error: { code: "NOT_FOUND", message: "接口不存在" } });
  });

  app.register(registerRoutes);
  return app;
}

const isMain =
  typeof process.argv[1] === "string" &&
  import.meta.url === pathToFileURL(process.argv[1]).href;
if (isMain) {
  const app = buildApp();
  const port = Number(process.env.PORT ?? 4317);
  const host = process.env.HOST ?? "127.0.0.1";
  app.listen({ port, host }).catch((error) => {
    app.log.error(error);
    process.exit(1);
  });
  for (const signal of ["SIGINT", "SIGTERM"] as const) {
    process.on(signal, () => {
      app.close().then(() => process.exit(0));
    });
  }
}
