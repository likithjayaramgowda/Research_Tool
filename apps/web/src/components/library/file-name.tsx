import { cn } from "@/lib/utils";

/**
 * A file name or paper title, safe at any length.
 *
 * Long names with no spaces (a pasted hash, a path run together) have nowhere to break, and
 * would push the layout sideways. `wrap-anywhere` lets the browser break them at any letter, and
 * `min-w-0` lets a flex or grid parent shrink around them. The card variant keeps two lines
 * and ends with an ellipsis; the whole name stays in the page, so screen readers read all of
 * it, and `title` shows it on hover. The dialog variant shows every line.
 */
export function FileName({
  name,
  clamp = false,
  className,
}: {
  name: string;
  /** At most two lines, then an ellipsis. */
  clamp?: boolean;
  className?: string;
}) {
  return (
    <span
      data-testid="file-name"
      title={name}
      className={cn("block min-w-0 wrap-anywhere", clamp && "line-clamp-2", className)}
    >
      {name}
    </span>
  );
}
