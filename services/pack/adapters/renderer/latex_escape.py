"""Strict single-pass LaTeX escaping and Jinja2 environment helpers (SEC-007, RISK-T02)."""

from __future__ import annotations

from pathlib import Path

import jinja2
from markupsafe import Markup

_LATEX_ESCAPE_MAP: dict[str, str] = {
    "\\": r"\textbackslash{}",
    "{": r"\{",
    "}": r"\}",
    "$": r"\$",
    "&": r"\&",
    "#": r"\#",
    "_": r"\_",
    "%": r"\%",
    "~": r"\textasciitilde{}",
    "^": r"\textasciicircum{}",
    "₹": "INR ",
}


def escape_latex(text: str) -> str:
    """Escape LaTeX special characters in a single pass to prevent TeX injection (SEC-007)."""
    return "".join(_LATEX_ESCAPE_MAP.get(ch, ch) for ch in text)


def escape_latex_markup(value: object) -> Markup:
    """Escape untrusted values into `Markup`, preserving already-escaped `Markup` values."""
    if isinstance(value, Markup):
        return value
    if value is None:
        return Markup("")
    return Markup(escape_latex(str(value)))


def create_latex_jinja_env(templates_dir: Path | None = None) -> jinja2.Environment:
    """Create a Jinja2 environment configured with strict LaTeX auto-escaping (`finalize`)."""
    loader: jinja2.BaseLoader | None = (
        jinja2.FileSystemLoader(str(templates_dir)) if templates_dir is not None else None
    )
    env = jinja2.Environment(
        loader=loader,
        autoescape=False,
        finalize=escape_latex_markup,
    )
    env.filters["latex_escape"] = escape_latex_markup
    env.filters["e"] = escape_latex_markup
    return env


__all__ = [
    "create_latex_jinja_env",
    "escape_latex",
    "escape_latex_markup",
]
