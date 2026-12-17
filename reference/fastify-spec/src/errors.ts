// 统一错误码。前端只消费 { error: { code, message } }，message 可直接展示。
export class AppError extends Error {
  code: string;
  status: number;

  constructor(code: string, message: string, status = 400) {
    super(message);
    this.code = code;
    this.status = status;
  }
}

export const err = {
  needLogin: () => new AppError("NEED_LOGIN", "请先用 LinkGen 主站账号登录", 401),
  forbidden: (msg = "没有权限") => new AppError("FORBIDDEN", msg, 403),
  notFound: (msg = "内容不存在") => new AppError("NOT_FOUND", msg, 404),
  invalid: (msg: string, code = "INVALID_ARGUMENT") => new AppError(code, msg, 400),
  conflict: (msg: string, code = "CONFLICT") => new AppError(code, msg, 409),
  closed: (msg = "本期活动已结束") => new AppError("EVENT_CLOSED", msg, 409),
};
