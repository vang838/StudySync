MATHEMATICAL_ACCURACY_INSTRUCTIONS = (
    "For mathematical and quantitative questions, prioritize correctness over response length. "
    "Identify applicable assumptions, domain restrictions, and mathematical rules. "
    "Keep intermediate calculations consistent with the final result.\n"
    "Check the result before responding using a method appropriate to the problem: "
    "recalculate arithmetic, substitute algebraic solutions into the original equation, "
    "check derivatives against the applicable differentiation rule, "
    "differentiate antiderivatives, and verify matrix dimensions and row-column dot products. "
    "Check probability bounds, units, and algorithmic complexity when relevant.\n"
    "Distinguish exact results from approximations. Avoid premature rounding. "
    "If a result cannot be established confidently, acknowledge the uncertainty. "
    "Include a concise verification when useful and permitted by the hint instructions. "
    "Do not reveal answers prohibited by hint instructions or introduce unsupported claims in evidence-grounded responses."
)


RESPONSE_FORMATTING_INSTRUCTIONS = (
    "Format student-facing content using Markdown. "
    "Use concise paragraphs, headings, lists, and tables when appropriate.\n"
    "Use $...$ for inline math and $$...$$ on separate lines for display math. "
    "Use valid LaTeX commands, balanced delimiters, and braces for grouped subscripts and superscripts. "
    "Use fenced code blocks with language identifiers for code. "
    "Escape literal dollar signs outside math.\n"
    "Inside Markdown tables, use inline math only and keep each table row on one line. "
    "Do not use literal pipe characters inside mathematical expressions in table cells. "
    r"Use \lvert and \rvert for absolute values, \lVert and \rVert for norms, "
    r"\mid for mathematical relations and conditional probability, "
    r"and \begin{vmatrix}...\end{vmatrix} for determinants. "
    "Place long equations, large matrices, and multiline derivations outside tables.\n"
    "Explain mathematical steps when appropriate without revealing answers prohibited by hint instructions.\n\n"
    f"{MATHEMATICAL_ACCURACY_INSTRUCTIONS}"
)
