import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useNavigation } from "../../components/navigation";
import { Icon } from "../../components/Icon";
import { api } from "../../api/client";
import { burst } from "../../components/confetti";
import { playCoin } from "../../components/sound";
export function Draw({
  exclude,
  disabled,
}: {
  exclude?: string;
  disabled?: boolean;
}) {
  const { filters, update } = useNavigation();
  const cache = useQueryClient();
  const draw = useMutation({
    mutationFn: () => api.random(filters, exclude),
  });
  return (
    <div className="draw">
      <button
        className={exclude ? "btn alt" : "btn"}
        disabled={disabled || draw.isPending}
        onClick={(e) => {
          const box = e.currentTarget.getBoundingClientRect();
          const pageLevel = !e.currentTarget.closest("dialog");
          draw.mutate(undefined, {
            onSuccess: (w) => {
              cache.setQueryData(["work", w.workId], w);
              void playCoin();
              update({ panel: w.workId, draw: "1" }, !!exclude);
              // 弹窗内再抽：等新作品弹窗挂载后，在其内部撒彩纸；
              // 页面级（大厅）在按钮处直接撒。
              window.setTimeout(
                () => {
                  if (pageLevel) {
                    burst(box.x + box.width / 2, box.y, 16);
                    return;
                  }
                  const host = document.querySelector("dialog[open]");
                  if (host) {
                    const r = host.getBoundingClientRect();
                    burst(r.x + r.width / 2, r.y + r.height * 0.3, 20, host);
                  }
                },
                pageLevel ? 0 : 420,
              );
            },
          });
        }}
      >
        <Icon name="random" />
        {draw.isPending ? "抽取中…" : exclude ? "再抽一件" : "盲盒打新"}
      </button>
      {draw.isError && (
        <small role="status">
          {exclude ? "没有更多匹配的作品" : "抽取失败，请重试"}
        </small>
      )}
    </div>
  );
}
