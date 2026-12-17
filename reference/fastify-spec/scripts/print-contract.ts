// 输出 OpenAPI JSON：前端 `openapi-typescript` 的输入。
// 用法：npm run contract > openapi.json
import { contract } from "../src/contract.ts";

process.stdout.write(`${JSON.stringify(contract, null, 2)}\n`);
