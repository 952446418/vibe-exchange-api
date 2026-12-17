// 本会话内的已投标记：仅用于即时反映按钮态，刷新即清。
// 服务端「每件限投一次」仍是权威约束，重复提交会收到明确错误并如实展示。
const marks = new Set<string>();

export function markInvested(workId: string) {
  marks.add(workId);
}

export function hasInvested(workId: string) {
  return marks.has(workId);
}
