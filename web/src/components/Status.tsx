export function Status({
  query,
}: {
  query: { isError: boolean; refetch: () => unknown };
}) {
  return (
    <div className="panel empty" role="status">
      {query.isError ? (
        <>
          暂时无法获取数据　
          <button onClick={() => query.refetch()}>重新加载</button>
        </>
      ) : (
        "正在加载…"
      )}
    </div>
  );
}
export const number = (v: number) => v.toLocaleString("zh-CN");
export function time(value: string, date = false) {
  const d = new Date(value).toLocaleString("sv-SE", {
    timeZone: "Asia/Shanghai",
  });
  return (
    (date ? d.slice(5, 10).replace("-", ".") + "　" : "") + d.slice(11, 16)
  );
}
