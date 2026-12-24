import type { ComponentProps } from "react";

/** A secondary side panel action, styled like the links beside it. */
export function QuietAction(props: Omit<ComponentProps<"button">, "type" | "className">) {
  return (
    <button
      type="button"
      className="inline-flex items-center gap-1 text-sm text-muted-foreground underline-offset-4 hover:text-foreground hover:underline disabled:pointer-events-none disabled:opacity-50"
      {...props}
    />
  );
}
