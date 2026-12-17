import { animate } from "./motion";
import { useSearchParams } from "react-router-dom";
// 分类在 URL 中使用英文 slug（避免中文百分号编码），接口仍收中文值
const CATEGORY_SLUGS: Record<string, string> = {
  游戏: "game",
  工具: "tool",
  视频: "video",
  音频: "audio",
};
const CATEGORY_LABELS: Record<string, string> = Object.fromEntries(
  Object.entries(CATEGORY_SLUGS).map(([label, slug]) => [slug, label]),
);
export const toCategorySlug = (label: string) => CATEGORY_SLUGS[label] ?? label;
export const fromCategorySlug = (slug: string) => CATEGORY_LABELS[slug] ?? slug;

export function useNavigation() {
  const [params, set] = useSearchParams();
  function update(
    changes: Record<string, string>,
    replace = true,
    viewTransition = false,
  ) {
    const next = new URLSearchParams(params);
    for (const [key, value] of Object.entries(changes))
      value ? next.set(key, value) : next.delete(key);
    set(next, { replace, viewTransition });
  }
  const panel = params.get("panel") ?? "";
  const rawCategory = params.get("category");
  const filters = {
    q: params.get("q") || undefined,
    category: rawCategory ? fromCategorySlug(rawCategory) : undefined,
  };
  const open = (next: string) =>
    update(
      { panel: next, draw: "" },
      Boolean(panel),
      animate() && next.length === 36,
    );
  return {
    panel,
    drawn: params.has("draw"),
    open,
    filters,
    update,
    hallUrl:
      "/hall?" +
      new URLSearchParams(
        [...params].filter(([k]) => k === "category" || k === "q"),
      ),
  };
}
