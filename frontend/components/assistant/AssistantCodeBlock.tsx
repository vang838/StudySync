"use client";

import { useEffect, useState, type ComponentProps } from "react";
import type { ExtraProps } from "react-markdown";

import { getCodeBlockDetails } from "./assistant-code-block.mjs";

type AssistantCodeBlockProps = ComponentProps<"pre"> & ExtraProps;

type CopyStatus = "idle" | "copying" | "copied" | "error";

export default function AssistantCodeBlock({
  node,
  children,
  className,
  ...props
}: AssistantCodeBlockProps) {
  const details = getCodeBlockDetails(node);
  const [copyStatus, setCopyStatus] = useState<CopyStatus>("idle");

  useEffect(() => {
    if (copyStatus !== "copied") return;

    const timeout = window.setTimeout(() => {
      setCopyStatus("idle");
    }, 2000);

    return () => window.clearTimeout(timeout);
  }, [copyStatus]);

  async function handleCopy() {
    if (!details) return;

    setCopyStatus("copying");

    try {
      if (!navigator.clipboard?.writeText) {
        throw new Error("Clipboard access is unavailable.");
      }

      await navigator.clipboard.writeText(details.source);
      setCopyStatus("copied");
    } catch {
      setCopyStatus("error");
    }
  }

  if (!details) {
    return (
      <pre
        {...props}
        className={["rounded-md border border-border", className]
          .filter(Boolean)
          .join(" ")}
      >
        {children}
      </pre>
    );
  }

  const copyLabel =
    copyStatus === "copied"
      ? "Copied!"
      : copyStatus === "copying"
        ? "Copying..."
        : copyStatus === "error"
          ? "Retry copy"
          : "Copy code";

  return (
    <div className="min-w-0 overflow-hidden rounded-md border border-border bg-background">
      <div className="flex min-w-0 items-center justify-between gap-3 border-b border-border bg-muted/50 px-3 py-2">
        <span className="min-w-0 truncate text-xs font-medium text-muted-foreground">
          {details.language}
        </span>

        <button
          type="button"
          onClick={() => void handleCopy()}
          disabled={copyStatus === "copying"}
          className="shrink-0 rounded px-2 py-1 text-xs font-medium text-foreground transition-colors hover:bg-muted focus-visible:outline-2 focus-visible:outline-ring disabled:opacity-50"
        >
          {copyLabel}
        </button>

        <span role="status" className="sr-only">
          {copyStatus === "copied" && "Code copied to clipboard."}
        </span>
      </div>

      {copyStatus === "error" && (
        <p role="alert" className="px-3 pt-2 text-xs text-destructive">
          Unable to access the clipboard. Select the code to copy it manually.
        </p>
      )}

      <pre
        {...props}
        className={["max-w-full overflow-x-auto", className]
          .filter(Boolean)
          .join(" ")}
      >
        {children}
      </pre>
    </div>
  );
}
