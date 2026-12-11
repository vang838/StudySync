/**
 * @typedef {{
 *   type: string,
 *   value?: string,
 *   children?: CodeNode[]
 * }} CodeNode
 */

/**
 * @param {CodeNode} node
 * @returns {string}
 */
function getNodeText(node) {
  if (node.type === "text") return node.value ?? "";

  return node.children?.map(getNodeText).join("") ?? "";
}

/**
 * @param {import("react-markdown").ExtraProps["node"]} node
 * @returns {{ language: string, source: string } | null}
 */
export function getCodeBlockDetails(node) {
  const code = node?.children.find(
    (child) => child.type === "element" && child.tagName === "code",
  );

  if (!code || code.type !== "element") return null;

  const classNames = Array.isArray(code.properties.className)
    ? code.properties.className
    : [];

  if (
    classNames.some(
      (name) =>
        name === "math-display" ||
        name === "math-inline" ||
        name === "language-math",
    )
  ) {
    return null;
  }

  const languageClass = classNames.find(
    (name) => typeof name === "string" && name.startsWith("language-"),
  );

  const language =
    typeof languageClass === "string"
      ? languageClass.slice("language-".length)
      : "";

  return {
    language: language || "Plain text",
    source: getNodeText(code),
  };
}
